"""Read-only queries across the whole platform, for administrators."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.payments import NEEDS_A_PERSON, PaymentOutcome
from app.domain.venues import Status
from app.infrastructure.models import Booking, PaymentAttempt, PaymentEvent, User, Venue


@dataclass(frozen=True, slots=True)
class VenueSummary:
    id: UUID
    name: str
    address: str
    timezone: str
    status: Status
    owner_email: str


@dataclass(frozen=True, slots=True)
class PaymentToReview:
    """Money that arrived without confirming a booking. The booking can be unknown."""

    id: UUID
    received_at: datetime
    outcome: PaymentOutcome
    provider_payment_id: str | None
    provider_order_id: str | None
    amount_paise: int | None
    currency: str | None
    booking_id: UUID | None
    customer_email: str | None


def list_users(
    db: Session, *, email_part: str, limit: int, offset: int
) -> tuple[Sequence[User], int]:
    matches = User.email.contains(email_part.strip().lower(), autoescape=True)
    page = select(User).where(matches).order_by(User.email).limit(limit).offset(offset)
    total = db.scalar(select(func.count()).select_from(User).where(matches))
    return db.scalars(page).all(), total or 0


def list_venues(db: Session, *, limit: int, offset: int) -> tuple[list[VenueSummary], int]:
    rows = db.execute(
        select(Venue, User.email)
        .join(User, User.id == Venue.owner_id)
        .order_by(Venue.name, Venue.id)
        .limit(limit)
        .offset(offset)
    )
    venues = [
        VenueSummary(
            id=venue.id,
            name=venue.name,
            address=venue.address,
            timezone=venue.timezone,
            status=venue.status,
            owner_email=email,
        )
        for venue, email in rows
    ]
    return venues, db.scalar(select(func.count()).select_from(Venue)) or 0


def list_payments_to_review(
    db: Session, *, limit: int, offset: int
) -> tuple[list[PaymentToReview], int]:
    """Newest first."""
    needs_review = PaymentEvent.outcome.in_(NEEDS_A_PERSON)
    rows = db.execute(
        select(PaymentEvent, Booking.id, User.email)
        .outerjoin(PaymentAttempt, PaymentAttempt.id == PaymentEvent.payment_attempt_id)
        .outerjoin(Booking, Booking.id == PaymentAttempt.booking_id)
        .outerjoin(User, User.id == Booking.user_id)
        .where(needs_review)
        .order_by(PaymentEvent.received_at.desc(), PaymentEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    payments = [
        PaymentToReview(
            id=event.id,
            received_at=event.received_at,
            outcome=event.outcome,
            provider_payment_id=event.provider_payment_id,
            provider_order_id=event.provider_order_id,
            amount_paise=event.amount_paise,
            currency=event.currency,
            booking_id=booking_id,
            customer_email=email,
        )
        for event, booking_id, email in rows
        if event.outcome is not None
    ]
    total = db.scalar(select(func.count()).select_from(PaymentEvent).where(needs_review))
    return payments, total or 0
