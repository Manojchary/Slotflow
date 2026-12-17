"""Opening hours, slot creation and availability against real PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.users import Role
from app.infrastructure.models import Resource, Slot, SlotStatus
from app.repositories import venue_repository
from app.services import schedule_service
from tests.integration.conftest import LogIn
from tests.integration.test_venues import (
    RESOURCE,
    create_resource,
    create_venue,
    error_code,
)

pytestmark = pytest.mark.integration

KOLKATA = ZoneInfo("Asia/Kolkata")
EVERY_DAY = range(7)


def week(opens_at: str, closes_at: str) -> dict[str, Any]:
    return {
        "periods": [
            {"weekday": day, "opens_at": opens_at, "closes_at": closes_at} for day in EVERY_DAY
        ]
    }


@pytest.fixture
def resource_id(client: TestClient, log_in: LogIn) -> str:
    """A one-hour court in India that is open every day from 09:00 to 12:00."""
    log_in("owner", Role.OWNER)
    resource = create_resource(client, create_venue(client)["id"])
    path = f"/api/v1/owner/resources/{resource['id']}/opening-hours"
    assert client.put(path, json=week("09:00", "12:00")).status_code == 200
    return str(resource["id"])


def today() -> date:
    return datetime.now(KOLKATA).date()


def availability(client: TestClient, resource_id: str, **query: Any) -> Any:
    response = client.get(f"/api/v1/resources/{resource_id}/availability", params=query)
    assert response.status_code == 200, response.text
    return response.json()


def local_starts(body: Any) -> list[str]:
    return [
        datetime.fromisoformat(slot["starts_at"]).astimezone(KOLKATA).strftime("%Y-%m-%d %H:%M")
        for slot in body["slots"]
    ]


def test_customers_see_slots_for_the_venue_day(client: TestClient, resource_id: str) -> None:
    client.cookies.clear()
    tomorrow = today() + timedelta(days=1)
    body = availability(client, resource_id, date_from=tomorrow)
    assert body["timezone"] == "Asia/Kolkata"
    assert body["date_from"] == body["date_to"] == tomorrow.isoformat()
    assert local_starts(body) == [f"{tomorrow} {hour}:00" for hour in ("09", "10", "11")]
    assert body["slots"][0]["starts_at"] == f"{tomorrow}T03:30:00Z"


def test_day_boundaries_follow_the_venue_not_utc(client: TestClient, resource_id: str) -> None:
    path = f"/api/v1/owner/resources/{resource_id}/opening-hours"
    client.put(path, json=week("00:00", "00:00"))
    tomorrow = today() + timedelta(days=1)
    body = availability(client, resource_id, date_from=tomorrow)
    starts = local_starts(body)
    assert len(starts) == 24
    assert (starts[0], starts[-1]) == (f"{tomorrow} 00:00", f"{tomorrow} 23:00")
    # In UTC the first slot still belongs to the day before.
    assert body["slots"][0]["starts_at"] == f"{today()}T18:30:00Z"


def test_the_booking_window_ends_30_days_ahead(client: TestClient, resource_id: str) -> None:
    last_day = today() + timedelta(days=30)
    assert len(availability(client, resource_id, date_from=last_day)["slots"]) == 3
    after = availability(client, resource_id, date_from=last_day + timedelta(days=1))
    assert after["slots"] == []


def test_slots_that_have_started_are_not_offered(client: TestClient, resource_id: str) -> None:
    client.put(f"/api/v1/owner/resources/{resource_id}/opening-hours", json=week("00:00", "00:00"))
    body = availability(client, resource_id, date_from=today() - timedelta(days=2), date_to=today())
    now = datetime.now(UTC)
    assert all(datetime.fromisoformat(slot["starts_at"]) > now for slot in body["slots"])


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ({"date_from": "2026-01-02", "date_to": "2026-01-01"}, 422),
        ({"date_from": "2026-01-01", "date_to": "2026-02-01"}, 422),
        ({"date_from": "tomorrow"}, 400),
        ({"date_from": "9999-12-31"}, 200),
        ({"date_from": "0001-01-01"}, 200),
    ],
)
def test_date_ranges_are_checked(
    client: TestClient, resource_id: str, query: dict[str, str], status: int
) -> None:
    response = client.get(f"/api/v1/resources/{resource_id}/availability", params=query)
    assert response.status_code == status, response.text


def test_invalid_opening_hours_change_nothing(client: TestClient, resource_id: str) -> None:
    path = f"/api/v1/owner/resources/{resource_id}/opening-hours"
    overlapping = week("09:00", "12:00")
    overlapping["periods"] += week("11:00", "13:00")["periods"]
    rejected = {
        "backwards": (week("12:00", "09:00"), 422, "invalid_opening_hours"),
        "overlapping": (overlapping, 422, "overlapping_opening_hours"),
        "with a zone": (week("09:00Z", "12:00"), 422, "invalid_input"),
        "with seconds": (week("09:00:30", "12:00"), 422, "invalid_input"),
        "not a time": (week("nine", "12:00"), 400, "malformed_request"),
    }
    for name, (body, status, code) in rejected.items():
        response = client.put(path, json=body)
        assert (response.status_code, error_code(response)) == (status, code), name
    tomorrow = today() + timedelta(days=1)
    assert len(availability(client, resource_id, date_from=tomorrow)["slots"]) == 3


def test_schedule_changes_replace_future_slots_but_keep_unchanged_ones(
    client: TestClient, resource_id: str
) -> None:
    path = f"/api/v1/owner/resources/{resource_id}/opening-hours"
    tomorrow = today() + timedelta(days=1)
    before = availability(client, resource_id, date_from=tomorrow)["slots"]

    client.put(path, json=week("10:00", "13:00"))
    after = availability(client, resource_id, date_from=tomorrow)
    assert local_starts(after) == [f"{tomorrow} {hour}:00" for hour in ("10", "11", "12")]
    assert after["slots"][:2] == before[1:]

    client.put(path, json=week("09:00", "12:00"))
    assert availability(client, resource_id, date_from=tomorrow)["slots"] == before

    client.put(path, json={"periods": []})
    assert availability(client, resource_id, date_from=tomorrow)["slots"] == []


def test_changing_the_duration_replaces_future_slots(client: TestClient, resource_id: str) -> None:
    client.put(
        f"/api/v1/owner/resources/{resource_id}",
        json=RESOURCE | {"duration_minutes": 90, "status": "active"},
    )
    tomorrow = today() + timedelta(days=1)
    body = availability(client, resource_id, date_from=tomorrow)
    assert local_starts(body) == [f"{tomorrow} 09:00", f"{tomorrow} 10:30"]


def test_a_slot_in_progress_is_kept_when_the_schedule_changes(
    client: TestClient, db: Session, resource_id: str
) -> None:
    resource = venue_repository.get_resource(db, UUID(resource_id), lock=True)
    assert resource is not None
    day = today() + timedelta(days=3)
    nine = datetime.combine(day, time(9), tzinfo=KOLKATA).astimezone(UTC)
    resource.duration_minutes = 30
    schedule_service.update_slots(db, resource, nine + timedelta(minutes=5))
    db.commit()
    body = availability(client, resource_id, date_from=day)
    # 09:30 would overlap the slot that runs until 10:00. That slot itself can no longer be booked.
    assert local_starts(body) == [
        f"{day} {start}" for start in ("10:00", "10:30", "11:00", "11:30")
    ]
    running = db.scalars(
        select(Slot).where(Slot.starts_at == nine).execution_options(populate_existing=True)
    ).one()
    assert running.status is SlotStatus.RETAINED


def test_database_refuses_overlapping_open_slots(db: Session, resource_id: str) -> None:
    slot = db.scalars(select(Slot).order_by(Slot.starts_at)).first()
    assert slot is not None
    half_an_hour = timedelta(minutes=30)
    db.add(
        Slot(
            resource_id=slot.resource_id,
            starts_at=slot.starts_at + half_an_hour,
            ends_at=slot.ends_at + half_an_hour,
        )
    )
    with pytest.raises(IntegrityError, match="ex_slots_no_overlap"):
        db.flush()


def test_database_refuses_unknown_statuses(db: Session, resource_id: str) -> None:
    with pytest.raises(IntegrityError, match="ck_slots_status"):
        db.execute(text("UPDATE slots SET status = 'booked'"))


def test_missing_days_are_created_once_when_customers_look(
    client: TestClient, db: Session, resource_id: str
) -> None:
    """As if the resource was last opened ten days ago, then by many people at once."""
    cutoff = datetime.now(UTC) + timedelta(days=20)
    db.execute(text("DELETE FROM slots WHERE starts_at > :cutoff"), {"cutoff": cutoff})
    db.execute(update(Resource).values(slots_created_through=today() + timedelta(days=20)))
    db.commit()

    last_day = today() + timedelta(days=30)
    with ThreadPoolExecutor(max_workers=8) as pool:
        bodies = list(
            pool.map(lambda _: availability(client, resource_id, date_from=last_day), range(8))
        )
    assert all(len(body["slots"]) == 3 for body in bodies)
    open_slots = db.scalar(
        select(func.count()).select_from(Slot).where(Slot.status == SlotStatus.OPEN)
    )
    assert open_slots in range(30 * 3, 31 * 3 + 1)
