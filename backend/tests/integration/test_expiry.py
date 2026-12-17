"""Hold expiry: the task, its retries, the sweep, and what happens without a worker."""

import json
import time
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from celery import Celery
from celery.contrib.testing.worker import start_worker
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.domain.bookings import BookingStatus
from app.domain.errors import ConflictError
from app.domain.schedules import FreeSlot, local_date
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.celery_app import ExpiryQueue, build_celery
from app.infrastructure.database import build_engine, build_session_factory
from app.infrastructure.models import Booking, Slot
from app.infrastructure.redis import RedisGuard
from app.services import booking_service, expiry_service
from app.tasks import expiry
from tests.integration.booking_helpers import add_booking, add_slots, add_user
from tests.integration.test_booking_concurrency import active_bookings, at_the_same_time

pytestmark = pytest.mark.integration

PAST = -timedelta(seconds=1)


@pytest.fixture
def cache(redis_settings: Settings) -> AvailabilityCache:
    return AvailabilityCache(redis_settings, RedisGuard())


@pytest.fixture
def queue(redis_settings: Settings) -> ExpiryQueue:
    return ExpiryQueue(redis_settings, RedisGuard())


@pytest.fixture
def redis(redis_settings: Settings) -> Iterator[Redis]:
    with Redis.from_url(redis_settings.redis_url.get_secret_value()) as redis:
        yield redis


@pytest.fixture
def sessions(settings: Settings) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(settings.model_copy(update={"db_pool_size": 20}))
    yield build_session_factory(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def task_connections(
    sessions: sessionmaker[Session], cache: AvailabilityCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Point the tasks at the test database and Redis."""
    monkeypatch.setattr(expiry, "connections", lambda: (sessions, cache))


@pytest.fixture
def celery(redis_settings: Settings) -> Celery:
    app = build_celery(redis_settings)
    app.set_current()
    return app


@pytest.fixture
def slot(db: Session) -> Slot:
    return add_slots(db)[0]


def add_hold(db: Session, slot: Slot, expires_in: timedelta = PAST) -> Booking:
    user = add_user(db, str(uuid4()))
    return add_booking(db, user.id, slot, BookingStatus.HELD, expires_in=expires_in)


def status_of(db: Session, booking: Booking) -> BookingStatus:
    db.refresh(booking)
    status = booking.status
    db.commit()
    return status


def fill_cache(cache: AvailabilityCache, slot: Slot) -> Callable[[], bool]:
    """Store an entry for the slot's day, and return a check that it is still there."""
    day = local_date(slot.starts_at, "Asia/Kolkata")
    cache.put(slot.resource_id, {day: [FreeSlot(slot.id, slot.starts_at, slot.ends_at)]})
    return lambda: day in cache.get(slot.resource_id, [day])


# The task


def test_due_hold_expires_and_its_day_leaves_the_cache(
    db: Session, cache: AvailabilityCache, slot: Slot
) -> None:
    booking = add_hold(db, slot)
    is_cached = fill_cache(cache, slot)
    assert is_cached()
    expiry.expire_hold(str(booking.id))
    assert status_of(db, booking) is BookingStatus.EXPIRED
    assert not is_cached()


def test_running_the_task_again_changes_nothing(
    db: Session, cache: AvailabilityCache, slot: Slot
) -> None:
    booking = add_hold(db, slot)
    assert expiry_service.expire_hold(db, cache, booking.id)
    newer = add_hold(db, slot, expires_in=timedelta(minutes=5))
    is_cached = fill_cache(cache, slot)
    assert not expiry_service.expire_hold(db, cache, booking.id)
    assert is_cached()
    assert status_of(db, newer) is BookingStatus.HELD


def test_simultaneous_copies_of_the_task_expire_it_once(
    db: Session, cache: AvailabilityCache, sessions: sessionmaker[Session], slot: Slot
) -> None:
    booking = add_hold(db, slot)

    def expire(_: int) -> bool:
        with sessions() as session:
            return expiry_service.expire_hold(session, cache, booking.id)

    assert Counter(at_the_same_time(10, expire)) == {True: 1, False: 9}


def test_task_leaves_other_bookings_alone(
    db: Session, cache: AvailabilityCache, slot: Slot
) -> None:
    early = add_hold(db, slot, expires_in=timedelta(minutes=5))
    assert not expiry_service.expire_hold(db, cache, early.id)
    assert status_of(db, early) is BookingStatus.HELD
    # A payment arrived in time, so the old expiry time no longer matters.
    early.status = BookingStatus.CONFIRMED
    early.expires_at = datetime.now(UTC) + PAST
    db.commit()
    assert not expiry_service.expire_hold(db, cache, early.id)
    assert status_of(db, early) is BookingStatus.CONFIRMED
    assert not expiry_service.expire_hold(db, cache, uuid4())


# Retries


def failing(monkeypatch: pytest.MonkeyPatch, error: Exception, times: int) -> list[UUID]:
    """Make the service fail this many times before it works. Returns the attempts."""
    attempts: list[UUID] = []
    real = expiry_service.expire_hold

    def sometimes(db: Session, cache: AvailabilityCache, booking_id: UUID) -> bool:
        attempts.append(booking_id)
        if len(attempts) <= times:
            raise error
        return real(db, cache, booking_id)

    monkeypatch.setattr(expiry_service, "expire_hold", sometimes)
    return attempts


LOST_CONNECTION = OperationalError("SELECT", {}, Exception("server closed the connection"))


def test_task_retries_after_a_lost_connection(
    db: Session, celery: Celery, slot: Slot, monkeypatch: pytest.MonkeyPatch
) -> None:
    booking = add_hold(db, slot)
    attempts = failing(monkeypatch, LOST_CONNECTION, times=2)
    assert expiry.expire_hold.apply(args=[str(booking.id)]).successful()
    assert len(attempts) == 3
    assert status_of(db, booking) is BookingStatus.EXPIRED


def test_retries_are_bounded_and_the_sweep_recovers(
    db: Session, celery: Celery, slot: Slot, monkeypatch: pytest.MonkeyPatch
) -> None:
    booking = add_hold(db, slot)
    attempts = failing(monkeypatch, LOST_CONNECTION, times=100)
    assert expiry.expire_hold.apply(args=[str(booking.id)]).failed()
    assert len(attempts) == 6
    assert expiry.expire_hold.retry_backoff_max == 60
    expiry.sweep_overdue_holds()
    assert status_of(db, booking) is BookingStatus.EXPIRED


def test_a_bug_is_not_retried(
    db: Session, celery: Celery, slot: Slot, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = failing(monkeypatch, ValueError("bug"), times=100)
    assert expiry.expire_hold.apply(args=[str(uuid4())]).failed()
    assert len(attempts) == 1


# The queue and a real worker


def test_hold_queues_its_expiry_once(
    db: Session, cache: AvailabilityCache, queue: ExpiryQueue, redis: Redis, slot: Slot
) -> None:
    actor = add_user(db, "asha")
    for _ in range(2):  # The second call replays the first.
        hold = booking_service.create_hold(
            db, actor, cache, queue, slot_id=slot.id, idempotency_key="k"
        )
    (message,) = redis.lrange("slotflow", 0, -1)
    headers = json.loads(message)["headers"]
    assert headers["task"] == "slotflow.expire_hold"
    assert datetime.fromisoformat(headers["eta"]) == hold.expires_at + timedelta(seconds=1)
    assert str(hold.id) in headers["argsrepr"]


def test_worker_expires_a_hold_on_time(
    db: Session, queue: ExpiryQueue, celery: Celery, slot: Slot
) -> None:
    booking = add_hold(db, slot, expires_in=timedelta(seconds=2))
    queue.expire_at(booking.id, booking.expires_at)
    with start_worker(celery, perform_ping_check=False, pool="solo"):
        assert status_of(db, booking) is BookingStatus.HELD
        deadline = time.monotonic() + 15
        while status_of(db, booking) is BookingStatus.HELD and time.monotonic() < deadline:
            time.sleep(0.2)
    assert status_of(db, booking) is BookingStatus.EXPIRED


# Lost tasks and missing workers


def test_sweep_recovers_lost_tasks(
    db: Session, cache: AvailabilityCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(expiry_service, "SWEEP_BATCH", 2)
    slots = add_slots(db, count=7)
    overdue = [add_hold(db, slot) for slot in slots[:5]]
    running = add_hold(db, slots[5], expires_in=timedelta(minutes=5))
    paid = add_hold(db, slots[6])
    paid.status = BookingStatus.CONFIRMED
    db.commit()
    is_cached = fill_cache(cache, slots[0])

    assert expiry_service.sweep_overdue_holds(db, cache) == 5
    assert {status_of(db, booking) for booking in overdue} == {BookingStatus.EXPIRED}
    assert status_of(db, running) is BookingStatus.HELD
    assert status_of(db, paid) is BookingStatus.CONFIRMED
    assert not is_cached()
    assert expiry_service.sweep_overdue_holds(db, cache) == 0


def test_sweep_does_not_wait_for_a_busy_booking(
    db: Session, cache: AvailabilityCache, sessions: sessionmaker[Session], slot: Slot
) -> None:
    booking = add_hold(db, slot)
    with sessions() as other:
        other.scalars(select(Booking).where(Booking.id == booking.id).with_for_update()).one()
        assert expiry_service.sweep_overdue_holds(db, cache) == 0
    assert expiry_service.sweep_overdue_holds(db, cache) == 1


def test_without_a_worker_the_next_hold_expires_the_old_one(
    db: Session, cache: AvailabilityCache, queue: ExpiryQueue, slot: Slot
) -> None:
    booking = add_hold(db, slot)
    actor = add_user(db, "asha")
    is_cached = fill_cache(cache, slot)
    booking_service.create_hold(db, actor, cache, queue, slot_id=slot.id, idempotency_key="k")
    assert status_of(db, booking) is BookingStatus.EXPIRED
    assert active_bookings(db, slot) == 1
    assert not is_cached()


def test_expiry_and_new_holds_together_leave_one_active_booking(
    db: Session,
    cache: AvailabilityCache,
    queue: ExpiryQueue,
    sessions: sessionmaker[Session],
    slot: Slot,
) -> None:
    old = add_hold(db, slot)
    actors = [add_user(db, f"person{number}") for number in range(12)]

    def act(index: int) -> str:
        with sessions() as session:
            if index % 3 == 0:
                expiry_service.expire_hold(session, cache, old.id)
                return "task"
            if index % 3 == 1 and index > 6:
                expiry_service.sweep_overdue_holds(session, cache)
                return "sweep"
            try:
                booking_service.create_hold(
                    session, actors[index], cache, queue, slot_id=slot.id, idempotency_key="k"
                )
            except ConflictError:
                return "conflict"
            return "held"

    assert Counter(at_the_same_time(12, act))["held"] == 1
    assert status_of(db, old) is BookingStatus.EXPIRED
    assert active_bookings(db, slot) == 1
