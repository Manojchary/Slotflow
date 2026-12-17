"""Build bookable slots and people directly in the database, to keep booking tests short."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.domain.bookings import BookingStatus
from app.domain.users import Actor, Role
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.celery_app import ExpiryQueue
from app.infrastructure.models import Booking, Resource, Slot, User, Venue
from app.infrastructure.redis import RedisGuard
from tests.settings import make_settings

PRICE = 50_000


def no_redis() -> tuple[AvailabilityCache, ExpiryQueue]:
    """Redis is down in most booking tests, which shows that bookings do not need it."""
    settings, guard = make_settings(), RedisGuard()
    return AvailabilityCache(settings, guard), ExpiryQueue(settings, guard)


def add_user(db: Session, name: str, role: Role = Role.CUSTOMER) -> Actor:
    user = User(email=f"{name}@example.com", password_hash="unused", role=role)
    db.add(user)
    db.commit()
    return user.actor


def add_slots(
    db: Session, *, count: int = 1, starts_in: timedelta = timedelta(hours=2)
) -> list[Slot]:
    """Consecutive one-hour slots of a new court that belongs to a new owner."""
    owner = User(email=f"{uuid4()}@example.com", password_hash="unused", role=Role.OWNER)
    db.add(owner)
    db.flush()
    venue = Venue(owner_id=owner.id, name="City Courts", address="MG Road", timezone="Asia/Kolkata")
    resource = Resource(
        venue=venue, name="Court 1", duration_minutes=60, capacity=4, price_paise=PRICE
    )
    start = datetime.now(UTC) + starts_in
    hour = timedelta(hours=1)
    slots = [
        Slot(resource=resource, starts_at=start + index * hour, ends_at=start + (index + 1) * hour)
        for index in range(count)
    ]
    db.add_all(slots)
    db.commit()
    return slots


def add_booking(
    db: Session,
    user_id: UUID,
    slot: Slot,
    status: BookingStatus,
    expires_in: timedelta = timedelta(minutes=5),
) -> Booking:
    booking = Booking(
        user_id=user_id,
        slot_id=slot.id,
        status=status,
        expires_at=datetime.now(UTC) + expires_in,
        amount_paise=PRICE,
    )
    db.add(booking)
    db.commit()
    return booking
