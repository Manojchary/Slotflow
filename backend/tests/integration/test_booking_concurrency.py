"""Many people booking at the same time, against real PostgreSQL."""

from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import ACCESS_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.core.security import create_access_token
from app.domain.bookings import BookingStatus
from app.domain.errors import ConflictError
from app.domain.users import Role
from app.infrastructure.database import build_engine, build_session_factory
from app.infrastructure.models import Booking, IdempotencyRecord, Slot, SlotStatus, User
from app.main import create_app
from app.repositories import slot_repository, venue_repository
from app.services import booking_service, schedule_service
from tests.integration.booking_helpers import add_booking, add_slots, add_user, no_redis

pytestmark = pytest.mark.integration

PEOPLE = 100


def at_the_same_time[Result](count: int, action: Callable[[int], Result]) -> list[Result]:
    """Run the action in this many threads, all released at once."""
    barrier = Barrier(count)

    def run(index: int) -> Result:
        barrier.wait(timeout=30)
        return action(index)

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(run, range(count)))


def active_bookings(db: Session, slot: Slot) -> int | None:
    return db.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.slot_id == slot.id,
            Booking.status.in_([BookingStatus.HELD, BookingStatus.CONFIRMED]),
        )
    )


@pytest.mark.parametrize("connections", [10, 40])
def test_100_people_hold_one_slot_and_exactly_one_succeeds(
    settings: Settings, db: Session, connections: int
) -> None:
    """Runs with the normal connection pool, and with enough for real pressure on the lock."""
    (slot,) = add_slots(db)
    people = [
        User(email=f"person{number}@example.com", password_hash="unused", role=Role.CUSTOMER)
        for number in range(PEOPLE)
    ]
    db.add_all(people)
    db.commit()
    cookies = [f"{ACCESS_COOKIE}={create_access_token(user.id, settings)}" for user in people]
    app = create_app(
        settings.model_copy(update={"db_pool_size": connections, "db_max_overflow": 0})
    )

    with TestClient(app, raise_server_exceptions=False) as client:

        def hold(index: int) -> Any:
            return client.post(
                "/api/v1/bookings/holds",
                json={"slot_id": str(slot.id)},
                headers={
                    CSRF_HEADER: "1",
                    "Idempotency-Key": str(uuid4()),
                    "Cookie": cookies[index],
                },
            )

        responses = at_the_same_time(PEOPLE, hold)

    assert Counter(response.status_code for response in responses) == {201: 1, 409: 99}
    refusals = {
        response.json()["error"]["code"] for response in responses if response.status_code == 409
    }
    assert refusals == {"slot_unavailable"}
    winner = next(response.json() for response in responses if response.status_code == 201)
    assert active_bookings(db, slot) == 1
    booking = db.scalars(select(Booking)).one()
    assert str(booking.id) == winner["id"]
    assert db.scalar(select(func.count()).select_from(IdempotencyRecord)) == PEOPLE


def test_an_expired_hold_is_replaced_by_exactly_one_of_many(
    settings: Settings, db: Session
) -> None:
    (slot,) = add_slots(db)
    old = add_booking(
        db, add_user(db, "late").id, slot, BookingStatus.HELD, expires_in=-timedelta(seconds=1)
    )
    actors = [add_user(db, f"person{number}") for number in range(20)]
    engine = build_engine(settings.model_copy(update={"db_pool_size": 20}))
    sessions = build_session_factory(engine)

    def hold(index: int) -> bool:
        with sessions() as session:
            try:
                booking_service.create_hold(
                    session, actors[index], *no_redis(), slot_id=slot.id, idempotency_key="k"
                )
            except ConflictError:
                return False
            return True

    assert Counter(at_the_same_time(20, hold)) == {True: 1, False: 19}
    engine.dispose()
    db.refresh(old)
    assert old.status is BookingStatus.EXPIRED
    assert active_bookings(db, slot) == 1


def test_simultaneous_first_use_of_one_key_creates_one_hold(
    settings: Settings, db: Session
) -> None:
    (slot,) = add_slots(db)
    actor = add_user(db, "impatient")
    engine = build_engine(settings.model_copy(update={"db_pool_size": 20}))
    sessions = build_session_factory(engine)

    def hold(_: int) -> booking_service.BookingDetails:
        with sessions() as session:
            return booking_service.create_hold(
                session, actor, *no_redis(), slot_id=slot.id, idempotency_key="same-key"
            )

    results = at_the_same_time(20, hold)
    engine.dispose()
    assert all(result == results[0] for result in results)
    assert active_bookings(db, slot) == 1
    assert db.scalar(select(func.count()).select_from(IdempotencyRecord)) == 1


def test_holds_and_schedule_changes_never_lose_a_booked_slot(
    settings: Settings, db: Session
) -> None:
    """Withdrawing every slot while people book them must keep exactly the booked ones."""
    slots = add_slots(db, count=15)
    actors = [add_user(db, f"person{number}") for number in range(15)]
    engine = build_engine(settings.model_copy(update={"db_pool_size": 16}))
    sessions = build_session_factory(engine)

    def act(index: int) -> bool:
        with sessions() as session:
            if index == 15:
                resource = venue_repository.get_resource(session, slots[0].resource_id, lock=True)
                assert resource is not None
                now = slot_repository.database_now(session)
                schedule_service.update_slots(session, resource, now)
                session.commit()
                return False
            try:
                booking_service.create_hold(
                    session,
                    actors[index],
                    *no_redis(),
                    slot_id=slots[index].id,
                    idempotency_key="k",
                )
            except ConflictError:
                return False
            return True

    held = at_the_same_time(16, act)
    engine.dispose()
    db.expire_all()
    for slot, was_held in zip(slots, held, strict=False):
        expected = SlotStatus.RETAINED if was_held else SlotStatus.WITHDRAWN
        assert slot.status is expected
        assert active_bookings(db, slot) == int(was_held)
