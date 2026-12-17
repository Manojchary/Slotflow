"""Payment queries. The calling service owns the transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.domain.payments import CapturedPayment
from app.infrastructure.models import PaymentAttempt, PaymentEvent


def latest_attempt(db: Session, booking_id: UUID, *, lock: bool = False) -> PaymentAttempt | None:
    """To lock an attempt, lock its booking first. Everyone then waits in the same order."""
    query = (
        select(PaymentAttempt)
        .where(PaymentAttempt.booking_id == booking_id)
        .order_by(PaymentAttempt.created_at.desc(), PaymentAttempt.id.desc())
        .limit(1)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)


def booking_id_of_order(db: Session, provider_order_id: str) -> UUID | None:
    return db.scalar(
        select(PaymentAttempt.booking_id).where(
            PaymentAttempt.provider_order_id == provider_order_id
        )
    )


def lock_attempt_of_order(db: Session, provider_order_id: str) -> PaymentAttempt:
    return db.scalars(
        select(PaymentAttempt)
        .where(PaymentAttempt.provider_order_id == provider_order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def record_event(
    db: Session, *, provider_event_id: str, event_type: str, payment: CapturedPayment | None
) -> None:
    """Add the event to the ledger, unless an earlier delivery already did."""
    details = {}
    if payment is not None:
        details = {
            "provider_order_id": payment.order_id,
            "provider_payment_id": payment.payment_id,
            "amount_paise": payment.amount_paise,
            "currency": payment.currency,
        }
    db.execute(
        insert(PaymentEvent)
        .values(provider_event_id=provider_event_id, event_type=event_type, **details)
        .on_conflict_do_nothing(index_elements=[PaymentEvent.provider_event_id])
    )


def lock_event(db: Session, provider_event_id: str) -> PaymentEvent:
    return db.scalars(
        select(PaymentEvent)
        .where(PaymentEvent.provider_event_id == provider_event_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
