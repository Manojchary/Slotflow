from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.bookings import BookingStatus
from app.domain.errors import ConflictError
from app.domain.users import Role
from app.domain.venues import Status
from app.infrastructure.database import violated_constraint
from app.infrastructure.models import Booking, IdempotencyRecord, Slot, SlotStatus, User
from app.repositories import booking_repository, slot_repository, venue_repository
from app.services import booking_service, schedule_service
from tests.integration.booking_helpers import PRICE, add_booking, add_slots, add_user, no_redis
from tests.integration.conftest import LogIn
from tests.integration.test_venues import error_code

pytestmark = pytest.mark.integration

PAST = -timedelta(seconds=1)


def hold(client: TestClient, slot_id: UUID, key: str | None = None) -> Any:
    return client.post(
        "/api/v1/bookings/holds",
        json={"slot_id": str(slot_id)},
        headers={"Idempotency-Key": key or str(uuid4())},
    )


def cancel(client: TestClient, booking_id: UUID) -> Any:
    return client.post(f"/api/v1/bookings/{booking_id}/cancel")


def count(db: Session, model: type[Booking] | type[IdempotencyRecord]) -> int | None:
    return db.scalar(select(func.count()).select_from(model))


def status_of(db: Session, booking: Booking) -> BookingStatus:
    db.refresh(booking)
    return booking.status


def user_id(db: Session, name: str) -> UUID:
    return db.scalars(select(User.id).where(User.email == f"{name}@example.com")).one()


def free_slots(client: TestClient, slot: Slot) -> list[str]:
    last = datetime.now(UTC).date() + timedelta(days=5)
    response = client.get(
        f"/api/v1/resources/{slot.resource_id}/availability",
        params={"date_to": str(last)},
    )
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["slots"]]


def keep_schedule(db: Session, slot: Slot) -> None:
    """Stop the first availability read from replacing the hand-made slots."""
    resource = venue_repository.get_resource(db, slot.resource_id)
    assert resource is not None
    resource.slots_created_through = datetime.now(UTC).date() + timedelta(days=60)
    db.commit()


# Holds


def test_hold_reserves_the_slot_at_the_current_price(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    slot, other = add_slots(db, count=2)
    keep_schedule(db, slot)
    log_in("asha", Role.CUSTOMER)
    assert free_slots(client, slot) == [str(slot.id), str(other.id)]

    before = datetime.now(UTC)
    response = hold(client, slot.id)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "held"
    assert body["amount_paise"] == PRICE
    assert body["slot_id"] == str(slot.id)
    assert body["venue_name"] == "City Courts"
    length = datetime.fromisoformat(body["expires_at"]) - before
    assert timedelta(minutes=4, seconds=50) < length < timedelta(minutes=5, seconds=10)

    assert free_slots(client, slot) == [str(other.id)]


def test_second_customer_gets_a_conflict(client: TestClient, db: Session, log_in: LogIn) -> None:
    (slot,) = add_slots(db)
    log_in("asha", Role.CUSTOMER)
    assert hold(client, slot.id).status_code == 201
    log_in("ravi", Role.CUSTOMER)
    response = hold(client, slot.id)
    assert response.status_code == 409
    assert error_code(response) == "slot_unavailable"
    assert count(db, Booking) == 1


def test_confirmed_booking_blocks_even_after_its_hold_time(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    (slot,) = add_slots(db)
    keep_schedule(db, slot)
    add_booking(db, add_user(db, "early").id, slot, BookingStatus.CONFIRMED, expires_in=PAST)
    log_in("asha", Role.CUSTOMER)
    assert hold(client, slot.id).status_code == 409
    assert free_slots(client, slot) == []


@pytest.mark.parametrize("reason", ["withdrawn", "retained", "resource", "venue", "started"])
def test_slot_that_is_not_bookable_cannot_be_held(
    client: TestClient, db: Session, log_in: LogIn, reason: str
) -> None:
    starts_in = PAST if reason == "started" else timedelta(hours=2)
    (slot,) = add_slots(db, starts_in=starts_in)
    if reason in ("withdrawn", "retained"):
        slot.status = SlotStatus(reason)
    elif reason == "resource":
        slot.resource.status = Status.INACTIVE
    elif reason == "venue":
        slot.resource.venue.status = Status.INACTIVE
    db.commit()
    log_in("asha", Role.CUSTOMER)
    response = hold(client, slot.id)
    assert response.status_code == 409
    assert error_code(response) == "slot_unavailable"
    assert count(db, Booking) == 0


def test_hold_never_outlives_the_start_of_the_slot(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    (slot,) = add_slots(db, starts_in=timedelta(minutes=2))
    log_in("asha", Role.CUSTOMER)
    body = hold(client, slot.id).json()
    assert body["expires_at"] == body["starts_at"]


def test_bad_hold_requests(client: TestClient, db: Session, log_in: LogIn) -> None:
    (slot,) = add_slots(db)
    assert hold(client, slot.id).status_code == 401
    log_in("asha", Role.CUSTOMER)
    body = {"slot_id": str(slot.id)}
    path = "/api/v1/bookings/holds"
    assert client.post(path, json=body).status_code == 400
    assert hold(client, slot.id, key="has space").status_code == 422
    assert hold(client, slot.id, key="k" * 256).status_code == 422
    for extra in ({"amount_paise": 1}, {"user_id": str(uuid4())}):
        response = client.post(path, json=body | extra, headers={"Idempotency-Key": "k"})
        assert response.status_code == 400
    blocked = client.post(
        path, json=body, headers={"Idempotency-Key": "k", "X-SlotFlow-Request": ""}
    )
    assert blocked.status_code == 403
    assert count(db, Booking) == 0


# Expiry


def test_overdue_hold_is_expired_by_the_next_hold(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    (slot,) = add_slots(db)
    keep_schedule(db, slot)
    old = add_booking(db, add_user(db, "late").id, slot, BookingStatus.HELD, expires_in=PAST)
    log_in("asha", Role.CUSTOMER)
    # It stops blocking the slot at once, although nothing has updated the row yet.
    assert free_slots(client, slot) == [str(slot.id)]
    assert status_of(db, old) is BookingStatus.HELD

    assert hold(client, slot.id).status_code == 201
    assert status_of(db, old) is BookingStatus.EXPIRED


def test_overdue_hold_is_shown_as_expired(client: TestClient, db: Session, log_in: LogIn) -> None:
    (slot,) = add_slots(db)
    log_in("asha", Role.CUSTOMER)
    old = add_booking(db, user_id(db, "asha"), slot, BookingStatus.HELD, expires_in=PAST)
    assert client.get(f"/api/v1/bookings/{old.id}").json()["status"] == "expired"
    (item,) = client.get("/api/v1/bookings/me").json()["items"]
    assert item["status"] == "expired"


# Idempotency


def test_same_key_and_slot_replays_the_hold(client: TestClient, db: Session, log_in: LogIn) -> None:
    (slot,) = add_slots(db)
    log_in("asha", Role.CUSTOMER)
    first = hold(client, slot.id, key="once")
    slot.resource.price_paise = 1
    db.commit()
    again = hold(client, slot.id, key="once")
    assert (again.status_code, again.json()) == (201, first.json())
    assert count(db, Booking) == 1


def test_same_key_replays_a_refusal(client: TestClient, db: Session, log_in: LogIn) -> None:
    (slot,) = add_slots(db)
    blocker = add_booking(db, add_user(db, "early").id, slot, BookingStatus.CONFIRMED)
    log_in("asha", Role.CUSTOMER)
    first = hold(client, slot.id, key="once")
    blocker.status = BookingStatus.CANCELLED
    db.commit()
    again = hold(client, slot.id, key="once")
    assert (again.status_code, error_code(again)) == (409, error_code(first))
    assert hold(client, slot.id, key="new").status_code == 201


def test_same_key_for_another_slot_is_a_conflict(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    slot, other = add_slots(db, count=2)
    log_in("asha", Role.CUSTOMER)
    assert hold(client, slot.id, key="once").status_code == 201
    response = hold(client, other.id, key="once")
    assert response.status_code == 409
    assert error_code(response) == "idempotency_key_reused"
    assert count(db, Booking) == 1


def test_keys_of_different_customers_are_separate(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    slot, other = add_slots(db, count=2)
    log_in("asha", Role.CUSTOMER)
    first = hold(client, slot.id, key="once").json()
    log_in("ravi", Role.CUSTOMER)
    second = hold(client, other.id, key="once")
    assert second.status_code == 201
    assert second.json()["id"] != first["id"]


def test_unknown_slot_does_not_use_up_the_key(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    (slot,) = add_slots(db)
    log_in("asha", Role.CUSTOMER)
    assert hold(client, uuid4(), key="once").status_code == 404
    assert count(db, IdempotencyRecord) == 0
    assert hold(client, slot.id, key="once").status_code == 201


# The database guard


def test_database_refuses_a_second_active_booking(db: Session) -> None:
    (slot,) = add_slots(db)
    first, second = add_user(db, "first"), add_user(db, "second")
    add_booking(db, first.id, slot, BookingStatus.HELD)
    with pytest.raises(IntegrityError) as error:
        add_booking(db, second.id, slot, BookingStatus.CONFIRMED)
    assert violated_constraint(error.value) == "uq_active_booking_per_slot"


def test_only_the_active_booking_violation_becomes_a_conflict(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the check switched off, the index still decides. Other violations stay errors."""
    (slot,) = add_slots(db)
    actor = add_user(db, "asha")
    add_booking(db, add_user(db, "early").id, slot, BookingStatus.CONFIRMED)
    monkeypatch.setattr(booking_repository, "has_active_booking", lambda *_: False)
    with pytest.raises(ConflictError) as conflict:
        booking_service.create_hold(db, actor, *no_redis(), slot_id=slot.id, idempotency_key="a")
    assert conflict.value.code == "slot_unavailable"
    assert count(db, IdempotencyRecord) == 1

    db.execute(text("DELETE FROM bookings"))
    db.commit()

    def broken_add(session: Session, booking: Booking) -> None:
        booking.amount_paise = 0
        with session.begin_nested():
            session.add(booking)

    monkeypatch.setattr(booking_repository, "add", broken_add)
    with pytest.raises(IntegrityError) as error:
        booking_service.create_hold(db, actor, *no_redis(), slot_id=slot.id, idempotency_key="b")
    assert violated_constraint(error.value) == "ck_bookings_amount_positive"
    db.rollback()
    # The failure left nothing behind, so the same key can be tried again.
    assert count(db, IdempotencyRecord) == 1


# History and access


def test_history_is_private_paged_and_newest_first(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    slots = add_slots(db, count=4)
    log_in("asha", Role.CUSTOMER)
    ids = [hold(client, slot.id).json()["id"] for slot in slots[:3]]
    log_in("ravi", Role.CUSTOMER)
    other = hold(client, slots[3].id).json()["id"]
    assert [b["id"] for b in client.get("/api/v1/bookings/me").json()["items"]] == [other]

    log_in("asha", Role.CUSTOMER)
    page = client.get("/api/v1/bookings/me", params={"limit": 2}).json()
    assert page["total"] == 3
    assert [item["id"] for item in page["items"]] == [ids[2], ids[1]]
    client.cookies.clear()
    assert client.get("/api/v1/bookings/me").status_code == 401


def test_who_can_read_a_booking(client: TestClient, db: Session, log_in: LogIn) -> None:
    (slot,) = add_slots(db)
    booking = add_booking(db, add_user(db, "early").id, slot, BookingStatus.CONFIRMED)
    path = f"/api/v1/bookings/{booking.id}"
    for name, role in (("asha", Role.CUSTOMER), ("rival", Role.OWNER)):
        log_in(name, role)
        response = client.get(path)
        assert (response.status_code, error_code(response)) == (404, "booking_not_found")
    log_in("admin", Role.ADMIN)
    assert client.get(path).status_code == 200
    # The venue's own owner may read it.
    log_in("owner", Role.OWNER)
    slot.resource.venue.owner_id = user_id(db, "owner")
    db.commit()
    assert client.get(path).status_code == 200
    # Reading is not the same as cancelling.
    assert cancel(client, booking.id).status_code == 404


# Cancellation


def test_customer_cancels_and_the_slot_is_free_again(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    (slot,) = add_slots(db)
    keep_schedule(db, slot)
    log_in("asha", Role.CUSTOMER)
    booking = add_booking(db, user_id(db, "asha"), slot, BookingStatus.CONFIRMED)
    assert free_slots(client, slot) == []
    response = cancel(client, booking.id)
    assert (response.status_code, response.json()["status"]) == (200, "cancelled")
    assert free_slots(client, slot) == [str(slot.id)]
    again = cancel(client, booking.id)
    assert (again.status_code, error_code(again)) == (409, "invalid_booking_state")
    assert hold(client, slot.id).status_code == 201


def test_others_cannot_cancel_but_an_admin_can(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    (slot,) = add_slots(db)
    booking = add_booking(db, add_user(db, "early").id, slot, BookingStatus.CONFIRMED)
    log_in("ravi", Role.CUSTOMER)
    assert cancel(client, booking.id).status_code == 404
    assert cancel(client, uuid4()).status_code == 404
    assert status_of(db, booking) is BookingStatus.CONFIRMED
    log_in("admin", Role.ADMIN)
    assert cancel(client, booking.id).status_code == 200


@pytest.mark.parametrize("status", [BookingStatus.HELD, BookingStatus.EXPIRED])
def test_only_confirmed_bookings_can_be_cancelled(
    client: TestClient, db: Session, log_in: LogIn, status: BookingStatus
) -> None:
    (slot,) = add_slots(db)
    log_in("asha", Role.CUSTOMER)
    booking = add_booking(db, user_id(db, "asha"), slot, status)
    response = cancel(client, booking.id)
    assert (response.status_code, error_code(response)) == (409, "invalid_booking_state")
    assert status_of(db, booking) is status


def test_started_booking_cannot_be_cancelled(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    (slot,) = add_slots(db, starts_in=PAST)
    log_in("asha", Role.CUSTOMER)
    booking = add_booking(db, user_id(db, "asha"), slot, BookingStatus.CONFIRMED)
    response = cancel(client, booking.id)
    assert (response.status_code, error_code(response)) == (409, "too_late_to_cancel")


# Schedule changes


def test_schedule_change_keeps_booked_slots_but_not_expired_holds(db: Session) -> None:
    booked, overdue, free = add_slots(db, count=3)
    actor = add_user(db, "asha")
    booking = add_booking(db, actor.id, booked, BookingStatus.CONFIRMED)
    add_booking(db, actor.id, overdue, BookingStatus.HELD, expires_in=PAST)

    def change_schedule() -> None:
        resource = venue_repository.get_resource(db, booked.resource_id, lock=True)
        assert resource is not None
        schedule_service.update_slots(db, resource, slot_repository.database_now(db))
        db.commit()
        db.expire_all()

    change_schedule()
    assert [slot.status for slot in (booked, overdue, free)] == [
        SlotStatus.RETAINED,
        SlotStatus.WITHDRAWN,
        SlotStatus.WITHDRAWN,
    ]
    # Once the booking is gone, its time is released at the next change.
    booking.status = BookingStatus.CANCELLED
    db.commit()
    change_schedule()
    assert booked.status is SlotStatus.WITHDRAWN
