"""Payment states, and what a verified payment means for its booking."""

from dataclasses import dataclass
from enum import StrEnum

from app.domain.bookings import BookingStatus

CURRENCY = "INR"


class PaymentStatus(StrEnum):
    CREATING = "creating"  # Saved before the provider is asked for an order.
    OPEN = "open"
    FAILED = "failed"  # The provider gave no order. The next try reuses this attempt.
    PAID = "paid"
    NEEDS_REVIEW = "needs_review"  # Money arrived, but the booking was not confirmed.


class PaymentOutcome(StrEnum):
    """What processing one provider event led to."""

    CONFIRMED = "confirmed"
    ALREADY_RECORDED = "already_recorded"
    IGNORED = "ignored"
    # A person has to look at these. Nothing is refunded or reassigned automatically.
    LATE_PAYMENT = "late_payment"
    AMOUNT_MISMATCH = "amount_mismatch"
    BOOKING_MISMATCH = "booking_mismatch"
    EXTRA_PAYMENT = "extra_payment"
    UNKNOWN_ORDER = "unknown_order"


NEEDS_A_PERSON = {
    PaymentOutcome.LATE_PAYMENT,
    PaymentOutcome.AMOUNT_MISMATCH,
    PaymentOutcome.BOOKING_MISMATCH,
    PaymentOutcome.EXTRA_PAYMENT,
    PaymentOutcome.UNKNOWN_ORDER,
}


@dataclass(frozen=True, slots=True)
class CapturedPayment:
    """A payment that the provider has collected, taken from a verified message."""

    payment_id: str
    order_id: str | None
    amount_paise: int
    currency: str
    # Our own reference on the order. Only some messages include it.
    receipt: str | None = None


def judge_payment(
    payment: CapturedPayment, *, amount_paise: int, receipt: str, booking_status: BookingStatus
) -> PaymentOutcome:
    """Decide whether the payment confirms the booking.

    A hold that ran out stays expired, even if the slot is still free. Confirming it could take
    the slot from someone who is holding it.
    """
    if payment.receipt is not None and payment.receipt != receipt:
        return PaymentOutcome.BOOKING_MISMATCH
    if payment.amount_paise != amount_paise or payment.currency != CURRENCY:
        return PaymentOutcome.AMOUNT_MISMATCH
    if booking_status is not BookingStatus.HELD:
        return PaymentOutcome.LATE_PAYMENT
    return PaymentOutcome.CONFIRMED
