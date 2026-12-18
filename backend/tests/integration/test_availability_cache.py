"""The availability cache with a real Redis."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.deps import ACCESS_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.core.security import create_access_token
from app.domain.bookings import BookingStatus
from app.domain.schedules import local_date
from app.domain.users import Role
from app.domain.venues import Status
from app.infrastructure.models import Booking, Slot, User
from app.main import create_app
from app.repositories import slot_repository
from tests.integration.booking_helpers import add_slots, add_user

pytestmark = pytest.mark.integration

ZONE = "Asia/Kolkata"


@pytest.fixture
def client(redis_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(redis_settings), headers={CSRF_HEADER: "1"}) as client:
        yield client


@pytest.fixture
def redis(redis_settings: Settings) -> Iterator[Redis]:
    with Redis.from_url(redis_settings.redis_url.get_secret_value()) as redis:
        yield redis


@pytest.fixture
def slot(db: Session) -> Slot:
    """A free slot two days ahead, of a resource whose slots are already up to date."""
    (slot,) = add_slots(db, starts_in=timedelta(days=2))
    slot.resource.slots_created_through = datetime.now(UTC).date() + timedelta(days=60)
    db.commit()
    return slot


def log_in(client: TestClient, settings: Settings, user_id: UUID) -> None:
    client.cookies.set(ACCESS_COOKIE, create_access_token(user_id, settings))


def key(slot: Slot) -> str:
    return f"availability:v1:{slot.resource_id}:{local_date(slot.starts_at, ZONE)}"


def read(client: TestClient, slot: Slot, days: int = 0) -> list[str]:
    day = local_date(slot.starts_at, ZONE)
    response = client.get(
        f"/api/v1/resources/{slot.resource_id}/availability",
        params={"date_from": str(day), "date_to": str(day + timedelta(days=days))},
    )
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["slots"]]


def hold(client: TestClient, slot: Slot) -> Any:
    return client.post(
        "/api/v1/bookings/holds",
        json={"slot_id": str(slot.id)},
        headers={"Idempotency-Key": str(uuid4())},
    )


def test_second_read_comes_from_the_cache(
    client: TestClient, redis: Redis, slot: Slot, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert read(client, slot, days=2) == [str(slot.id)]
    assert 0 < int(redis.ttl(key(slot))) <= 20

    def unexpected(*_: object, **__: object) -> None:
        raise AssertionError("PostgreSQL was asked for slots")

    monkeypatch.setattr(slot_repository, "list_bookable", unexpected)
    # Days without free slots are cached too.
    assert read(client, slot, days=2) == [str(slot.id)]


def test_the_cache_can_be_turned_off(redis_settings: Settings, redis: Redis, slot: Slot) -> None:
    uncached = redis_settings.model_copy(update={"availability_cache_seconds": 0})
    with TestClient(create_app(uncached)) as client:
        assert read(client, slot) == [str(slot.id)]
        assert read(client, slot) == [str(slot.id)]
    assert redis.keys("availability:*") == []


def test_partly_cached_range_is_completed(client: TestClient, redis: Redis, slot: Slot) -> None:
    read(client, slot, days=3)
    redis.delete(key(slot))
    assert read(client, slot, days=3) == [str(slot.id)]


def test_unreadable_entry_is_replaced(client: TestClient, redis: Redis, slot: Slot) -> None:
    redis.set(key(slot), b"not what we stored")
    assert read(client, slot) == [str(slot.id)]
    assert redis.get(key(slot)) != b"not what we stored"


def test_cached_slot_disappears_when_it_starts(
    client: TestClient, db: Session, slot: Slot, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert read(client, slot) == [str(slot.id)]
    monkeypatch.setattr(slot_repository, "database_now", lambda _: slot.starts_at)
    assert read(client, slot) == []


def test_hidden_resource_is_not_served_from_the_cache(
    client: TestClient, db: Session, slot: Slot
) -> None:
    read(client, slot)
    slot.resource.status = Status.INACTIVE
    db.commit()
    assert client.get(f"/api/v1/resources/{slot.resource_id}/availability").status_code == 404


def test_hold_and_cancellation_invalidate(
    client: TestClient, db: Session, redis_settings: Settings, slot: Slot
) -> None:
    log_in(client, redis_settings, add_user(db, "asha").id)
    assert read(client, slot) == [str(slot.id)]
    booking_id = hold(client, slot).json()["id"]
    assert read(client, slot) == []

    db.execute(text("UPDATE bookings SET status = 'confirmed'"))
    db.commit()
    assert client.post(f"/api/v1/bookings/{booking_id}/cancel").status_code == 200
    assert read(client, slot) == [str(slot.id)]


def test_schedule_changes_invalidate_every_day(
    client: TestClient, db: Session, redis_settings: Settings, slot: Slot
) -> None:
    owner = db.scalars(select(User).where(User.role == Role.OWNER)).one()
    log_in(client, redis_settings, owner.id)
    path = f"/api/v1/owner/resources/{slot.resource_id}"
    week = [{"weekday": day, "opens_at": "09:00", "closes_at": "11:00"} for day in range(7)]
    assert read(client, slot, days=3) == [str(slot.id)]

    response = client.put(f"{path}/opening-hours", json={"periods": week})
    assert response.status_code == 200, response.text
    assert len(read(client, slot, days=3)) == 8

    details = {"name": "Court", "capacity": 1, "price_paise": 100, "status": "active"}
    assert client.put(path, json=details | {"duration_minutes": 30}).status_code == 200
    assert len(read(client, slot, days=3)) == 16


def test_stale_cache_cannot_cause_a_double_booking(
    client: TestClient, db: Session, redis: Redis, redis_settings: Settings, slot: Slot
) -> None:
    read(client, slot)
    stale = redis.get(key(slot))
    log_in(client, redis_settings, add_user(db, "asha").id)
    assert hold(client, slot).status_code == 201
    # As if the removal had failed, or a slow reader had stored the old answer.
    redis.set(key(slot), stale)  # type: ignore[arg-type]
    assert read(client, slot) == [str(slot.id)]

    log_in(client, redis_settings, add_user(db, "ravi").id)
    assert hold(client, slot).status_code == 409
    assert len(db.scalars(select(Booking)).all()) == 1


def test_everything_works_while_redis_is_down(settings: Settings, db: Session, slot: Slot) -> None:
    """`settings` points to a Redis address where nothing listens."""
    with TestClient(create_app(settings), headers={CSRF_HEADER: "1"}) as client:
        assert read(client, slot) == [str(slot.id)]
        log_in(client, settings, add_user(db, "asha").id)
        assert hold(client, slot).status_code == 201
        assert read(client, slot) == []
        assert hold(client, slot).status_code == 409
    assert db.scalars(select(Booking)).one().status is BookingStatus.HELD
