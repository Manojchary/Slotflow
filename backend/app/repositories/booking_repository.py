"""Booking queries. The calling service owns the transaction."""

from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.orm import Session, contains_eager, joinedload

from app.domain.bookings import BookingStatus
from app.infrastructure.models import Booking, Resource, Slot, User


def is_active() -> ColumnElement[bool]:
    """True for rows that occupy their slot right now. Overdue holds do not."""
    return or_(
        Booking.status == BookingStatus.CONFIRMED,
        and_(Booking.status == BookingStatus.HELD, Booking.expires_at > func.clock_timestamp()),
    )


def has_active_booking(db: Session, slot_id: UUID) -> bool:
    query = select(Booking.id).where(Booking.slot_id == slot_id, is_active())
    return db.scalar(query.limit(1)) is not None


def slots_with_active_booking(db: Session, slot_ids: Collection[UUID]) -> set[UUID]:
    return set(
        db.scalars(select(Booking.slot_id).where(Booking.slot_id.in_(slot_ids), is_active()))
    )


def expire_overdue_holds(db: Session, slot_id: UUID, now: datetime) -> None:
    """Take overdue holds out of the unique index. The caller must have locked the slot."""
    db.execute(
        update(Booking)
        .where(
            Booking.slot_id == slot_id,
            Booking.status == BookingStatus.HELD,
            Booking.expires_at <= now,
        )
        .values(status=BookingStatus.EXPIRED)
    )


def add(db: Session, booking: Booking) -> None:
    """Insert inside a savepoint, so that a refused row does not undo the caller's work."""
    with db.begin_nested():
        db.add(booking)


_WITH_PLACE = joinedload(Booking.slot).joinedload(Slot.resource).joinedload(Resource.venue)


def get(db: Session, booking_id: UUID, *, lock: bool = False) -> Booking | None:
    """Load a booking with its slot, resource and venue."""
    query = select(Booking).where(Booking.id == booking_id).options(_WITH_PLACE)
    if lock:
        query = query.with_for_update(of=Booking).execution_options(populate_existing=True)
    return db.scalar(query)


def lock_overdue_holds(db: Session, *, limit: int) -> Sequence[Booking]:
    """Lock some overdue holds, leaving out those that another transaction is handling."""
    return db.scalars(
        select(Booking)
        .where(Booking.status == BookingStatus.HELD, Booking.expires_at <= func.clock_timestamp())
        .options(_WITH_PLACE)
        .order_by(Booking.expires_at)
        .limit(limit)
        .with_for_update(of=Booking, skip_locked=True)
    ).all()


def list_of_user(
    db: Session, user_id: UUID, *, limit: int, offset: int
) -> tuple[Sequence[Booking], int]:
    """Return one page, newest first, and the total number of the user's bookings."""
    page = (
        select(Booking)
        .where(Booking.user_id == user_id)
        .options(_WITH_PLACE)
        .order_by(Booking.created_at.desc(), Booking.id.desc())
        .limit(limit)
        .offset(offset)
    )
    total = db.scalar(select(func.count()).select_from(Booking).where(Booking.user_id == user_id))
    return db.scalars(page).all(), total or 0


def list_of_venue(
    db: Session, venue_id: UUID, *, past: bool, limit: int, offset: int
) -> tuple[Sequence[tuple[Booking, str]], int]:
    """Bookings with their customers' emails, soonest first, or latest first for past ones.

    Holds that ran out are left out, because nobody is coming for them.
    """
    has_ended = Slot.ends_at <= func.clock_timestamp()
    relevant = and_(
        Resource.venue_id == venue_id,
        has_ended if past else ~has_ended,
        or_(is_active(), Booking.status == BookingStatus.CANCELLED),
    )
    order = Slot.starts_at.desc() if past else Slot.starts_at
    page = (
        select(Booking, User.email)
        .join(Booking.slot)
        .join(Slot.resource)
        .join(User, User.id == Booking.user_id)
        .where(relevant)
        .options(
            contains_eager(Booking.slot).contains_eager(Slot.resource).joinedload(Resource.venue)
        )
        .order_by(order, Booking.id)
        .limit(limit)
        .offset(offset)
    )
    total = db.scalar(
        select(func.count())
        .select_from(Booking)
        .join(Booking.slot)
        .join(Slot.resource)
        .where(relevant)
    )
    return [(booking, email) for booking, email in db.execute(page)], total or 0
