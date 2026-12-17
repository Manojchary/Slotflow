"""Booking states, and the rules for moving between them."""

from datetime import datetime, timedelta
from enum import StrEnum

from app.domain.errors import ConflictError

HOLD_DURATION = timedelta(minutes=5)


class BookingStatus(StrEnum):
    HELD = "held"
    CONFIRMED = "confirmed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


_NEXT: dict[BookingStatus, set[BookingStatus]] = {
    BookingStatus.HELD: {BookingStatus.CONFIRMED, BookingStatus.EXPIRED},
    BookingStatus.CONFIRMED: {BookingStatus.CANCELLED},
    BookingStatus.EXPIRED: set(),
    BookingStatus.CANCELLED: set(),
}


def ensure_transition(current: BookingStatus, new: BookingStatus) -> None:
    if new not in _NEXT[current]:
        raise ConflictError(
            "invalid_booking_state", f"This booking is {current.value} and cannot be {new.value}."
        )


def effective_status(status: BookingStatus, expires_at: datetime, now: datetime) -> BookingStatus:
    """An overdue hold counts as expired, even before anything has updated its row."""
    if status is BookingStatus.HELD and expires_at <= now:
        return BookingStatus.EXPIRED
    return status


def hold_expiry(now: datetime, slot_starts_at: datetime) -> datetime:
    """A hold never outlives the moment its slot starts."""
    return min(now + HOLD_DURATION, slot_starts_at)


def ensure_can_cancel_now(status: BookingStatus, slot_starts_at: datetime, now: datetime) -> None:
    ensure_transition(status, BookingStatus.CANCELLED)
    if slot_starts_at <= now:
        raise ConflictError(
            "too_late_to_cancel", "This booking has already started, so it cannot be cancelled."
        )
