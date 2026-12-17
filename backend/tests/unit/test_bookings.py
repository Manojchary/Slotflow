from datetime import UTC, datetime, timedelta

import pytest

from app.domain.bookings import (
    BookingStatus,
    effective_status,
    ensure_can_cancel_now,
    ensure_transition,
    hold_expiry,
)
from app.domain.errors import ConflictError

HELD, CONFIRMED = BookingStatus.HELD, BookingStatus.CONFIRMED
EXPIRED, CANCELLED = BookingStatus.EXPIRED, BookingStatus.CANCELLED
NOW = datetime(2026, 1, 5, 9, tzinfo=UTC)
SECOND = timedelta(seconds=1)

ALLOWED = {(HELD, CONFIRMED), (HELD, EXPIRED), (CONFIRMED, CANCELLED)}


@pytest.mark.parametrize("current", BookingStatus)
@pytest.mark.parametrize("new", BookingStatus)
def test_only_the_documented_transitions_are_possible(
    current: BookingStatus, new: BookingStatus
) -> None:
    if (current, new) in ALLOWED:
        ensure_transition(current, new)
    else:
        with pytest.raises(ConflictError) as error:
            ensure_transition(current, new)
        assert error.value.code == "invalid_booking_state"


def test_a_hold_ends_at_its_exact_expiry_time() -> None:
    assert effective_status(HELD, NOW + SECOND, NOW) is HELD
    assert effective_status(HELD, NOW, NOW) is EXPIRED
    assert effective_status(CONFIRMED, NOW - SECOND, NOW) is CONFIRMED


def test_a_hold_lasts_five_minutes_but_never_past_the_start() -> None:
    assert hold_expiry(NOW, NOW + timedelta(hours=1)) == NOW + timedelta(minutes=5)
    assert hold_expiry(NOW, NOW + timedelta(minutes=2)) == NOW + timedelta(minutes=2)


def test_cancellation_is_possible_until_the_slot_starts() -> None:
    ensure_can_cancel_now(CONFIRMED, NOW + SECOND, NOW)
    with pytest.raises(ConflictError) as error:
        ensure_can_cancel_now(CONFIRMED, NOW, NOW)
    assert error.value.code == "too_late_to_cancel"
