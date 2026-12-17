"""Ending holds that ran out of time. Creating a hold does the same for its own slot."""

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.domain.bookings import BookingStatus, effective_status, ensure_transition
from app.domain.schedules import local_date
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.models import Booking
from app.repositories import booking_repository, slot_repository

logger = logging.getLogger(__name__)

SWEEP_BATCH = 200


def expire_hold(db: Session, cache: AvailabilityCache, booking_id: UUID) -> bool:
    """Expire one hold if it is due. Doing this again, or too early, changes nothing."""
    booking = booking_repository.get(db, booking_id, lock=True)
    if booking is None or booking.status is not BookingStatus.HELD:
        return False
    # Read the clock after waiting for the lock, not before.
    now = slot_repository.database_now(db)
    if effective_status(booking.status, booking.expires_at, now) is not BookingStatus.EXPIRED:
        return False
    _expire(booking)
    db.commit()
    _forget(cache, booking)
    logger.info("Booking %s expired", booking.id)
    return True


def sweep_overdue_holds(db: Session, cache: AvailabilityCache) -> int:
    """Expire every overdue hold that nothing else has handled, and return how many."""
    total = 0
    while bookings := booking_repository.lock_overdue_holds(db, limit=SWEEP_BATCH):
        for booking in bookings:
            _expire(booking)
        db.commit()
        for booking in bookings:
            _forget(cache, booking)
        total += len(bookings)
    if total:
        logger.info("The sweep expired %s overdue holds", total)
    return total


def _expire(booking: Booking) -> None:
    ensure_transition(booking.status, BookingStatus.EXPIRED)
    booking.status = BookingStatus.EXPIRED


def _forget(cache: AvailabilityCache, booking: Booking) -> None:
    resource = booking.slot.resource
    cache.forget(resource.id, [local_date(booking.slot.starts_at, resource.venue.timezone)])
