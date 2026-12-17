"""Starting a payment, and acting on what the provider reports about it."""

import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.domain.access import ensure_can_view_booking
from app.domain.bookings import BookingStatus, effective_status, ensure_transition
from app.domain.errors import ConflictError, NotFoundError, ServiceUnavailableError
from app.domain.payments import (
    CURRENCY,
    NEEDS_A_PERSON,
    CapturedPayment,
    PaymentOutcome,
    PaymentStatus,
    judge_payment,
)
from app.domain.schedules import local_date
from app.domain.users import Actor
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.models import Booking, PaymentAttempt, PaymentEvent
from app.infrastructure.razorpay import PaymentProviderError, RazorpayGateway
from app.repositories import booking_repository, payment_repository, slot_repository

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Checkout:
    """What the browser needs to open Razorpay Checkout. All of it is public."""

    key_id: str
    order_id: str
    amount_paise: int
    currency: str
    expires_at: datetime


def start_payment(
    db: Session, actor: Actor, gateway: RazorpayGateway, booking_id: UUID
) -> Checkout:
    """Create the provider order for a hold. Calling this again returns the same order.

    The attempt is saved before the provider is called, and no lock is held during the call. If
    anything fails in between, the next call finds the order by the attempt's receipt.
    """
    key_id = gateway.key_id
    booking, attempt = _lock_payable(db, actor, booking_id)
    if attempt is None or attempt.provider_order_id is None:
        may_exist = attempt is not None
        if attempt is None:
            attempt = PaymentAttempt(booking_id=booking.id, amount_paise=booking.amount_paise)
            db.add(attempt)
        attempt.status = PaymentStatus.CREATING
        db.commit()
        order_id = _create_order(db, gateway, attempt, may_exist=may_exist)
        _save_order(db, attempt, order_id)
        # The hold may have run out during the call. The order is kept, so that a payment for it
        # can still be recognised, but it is not offered any more.
        booking, attempt = _lock_payable(db, actor, booking_id)
    db.commit()
    if attempt is None or attempt.provider_order_id is None:
        raise RuntimeError(f"Booking {booking_id} has no order after creating one")
    return Checkout(
        key_id=key_id,
        order_id=attempt.provider_order_id,
        amount_paise=attempt.amount_paise,
        currency=CURRENCY,
        expires_at=booking.expires_at,
    )


def _lock_payable(
    db: Session, actor: Actor, booking_id: UUID
) -> tuple[Booking, PaymentAttempt | None]:
    """Only the customer who made the booking can pay for it, and only during the hold."""
    booking = booking_repository.get(db, booking_id, lock=True)
    if booking is None or booking.user_id != actor.id:
        raise NotFoundError("booking_not_found", "Booking not found.")
    attempt = payment_repository.latest_attempt(db, booking.id, lock=True)
    now = slot_repository.database_now(db)
    status = effective_status(booking.status, booking.expires_at, now)
    if status is BookingStatus.EXPIRED:
        raise ConflictError("hold_expired", "This hold has ended. Please choose a time again.")
    if status is not BookingStatus.HELD:
        raise ConflictError("invalid_booking_state", f"This booking is already {status.value}.")
    if attempt is not None and attempt.status is PaymentStatus.NEEDS_REVIEW:
        raise ConflictError("payment_under_review", "Your payment is being checked.")
    return booking, attempt


def _create_order(
    db: Session, gateway: RazorpayGateway, attempt: PaymentAttempt, *, may_exist: bool
) -> str:
    try:
        return gateway.create_order(
            receipt=attempt.receipt, amount_paise=attempt.amount_paise, may_exist=may_exist
        )
    except PaymentProviderError as exc:
        logger.warning("No order for payment attempt %s: %s", attempt.id, exc)
        _relock(db, attempt)
        if attempt.provider_order_id is None:
            attempt.status = PaymentStatus.FAILED
        db.commit()
        raise ServiceUnavailableError(
            "payment_provider_unavailable", "The payment could not be started. Please try again."
        ) from None


def _save_order(db: Session, attempt: PaymentAttempt, order_id: str) -> None:
    _relock(db, attempt)
    # A simultaneous request may have saved an order first. Then everyone uses that one.
    if attempt.provider_order_id is None:
        attempt.provider_order_id = order_id
        attempt.status = PaymentStatus.OPEN
        logger.info("Payment attempt %s has order %s", attempt.id, order_id)
    db.commit()


def _relock(db: Session, attempt: PaymentAttempt) -> None:
    booking_repository.get(db, attempt.booking_id, lock=True)
    db.refresh(attempt, with_for_update=True)


def get_payment(db: Session, actor: Actor, booking_id: UUID) -> PaymentAttempt:
    """The state of a booking's payment. Only a verified event can make it paid."""
    booking = booking_repository.get(db, booking_id)
    if booking is None:
        raise NotFoundError("booking_not_found", "Booking not found.")
    ensure_can_view_booking(
        actor,
        customer_id=booking.user_id,
        venue_owner_id=booking.slot.resource.venue.owner_id,
    )
    attempt = payment_repository.latest_attempt(db, booking.id)
    if attempt is None:
        raise NotFoundError("payment_not_found", "No payment has been started.")
    return attempt


def handle_event(
    db: Session,
    cache: AvailabilityCache,
    *,
    provider_event_id: str,
    event_type: str,
    payment: CapturedPayment | None,
) -> PaymentOutcome:
    """Process one verified event. The same event can safely arrive any number of times.

    The receipt is committed first. The outcome is committed together with its effects, so if
    processing fails, the event stays unprocessed and the provider's next delivery finishes it.
    """
    payment_repository.record_event(
        db, provider_event_id=provider_event_id, event_type=event_type, payment=payment
    )
    db.commit()

    event = payment_repository.lock_event(db, provider_event_id)
    if event.outcome is not None:
        db.commit()
        return event.outcome
    booking = None
    if payment is None:
        outcome = PaymentOutcome.IGNORED
    else:
        outcome, booking = _apply(db, event, payment)
    # Read the time first. The query would otherwise save a half-filled event.
    processed_at = slot_repository.database_now(db)
    event.outcome, event.processed_at = outcome, processed_at
    db.commit()

    if booking is not None and outcome is PaymentOutcome.CONFIRMED:
        resource = booking.slot.resource
        cache.forget(resource.id, [local_date(booking.slot.starts_at, resource.venue.timezone)])
    level = logging.WARNING if outcome in NEEDS_A_PERSON else logging.INFO
    logger.log(level, "Payment event %s: %s", event.id, outcome.value)
    return outcome


def _apply(
    db: Session, event: PaymentEvent, payment: CapturedPayment
) -> tuple[PaymentOutcome, Booking | None]:
    if payment.order_id is None:
        return PaymentOutcome.UNKNOWN_ORDER, None
    booking_id = payment_repository.booking_id_of_order(db, payment.order_id)
    if booking_id is None:
        return PaymentOutcome.UNKNOWN_ORDER, None
    # This lock decides between the payment and the expiry of the hold.
    booking = booking_repository.get(db, booking_id, lock=True)
    if booking is None:
        raise RuntimeError(f"Booking {booking_id} is missing")
    attempt = payment_repository.lock_attempt_of_order(db, payment.order_id)
    event.payment_attempt_id = attempt.id

    if attempt.provider_payment_id == payment.payment_id:
        return PaymentOutcome.ALREADY_RECORDED, booking
    if attempt.provider_payment_id is not None:
        return PaymentOutcome.EXTRA_PAYMENT, booking

    now = slot_repository.database_now(db)
    status = effective_status(booking.status, booking.expires_at, now)
    outcome = judge_payment(
        payment, amount_paise=attempt.amount_paise, receipt=attempt.receipt, booking_status=status
    )
    attempt.provider_payment_id = payment.payment_id
    if outcome is PaymentOutcome.CONFIRMED:
        ensure_transition(status, BookingStatus.CONFIRMED)
        booking.status = BookingStatus.CONFIRMED
        attempt.status = PaymentStatus.PAID
    else:
        attempt.status = PaymentStatus.NEEDS_REVIEW
    return outcome, booking
