from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.payments import PaymentOutcome, PaymentStatus
from app.infrastructure.database import Base
from app.infrastructure.models.columns import enum_column


class PaymentAttempt(Base):
    """One provider order for one booking. Its state is separate from the booking's state."""

    __tablename__ = "payment_attempts"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        Index(
            "uq_live_payment_attempt_per_booking",
            "booking_id",
            unique=True,
            postgresql_where=text("status <> 'failed'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("uuidv7()"))
    booking_id: Mapped[UUID] = mapped_column(ForeignKey("bookings.id"), index=True)
    status: Mapped[PaymentStatus] = mapped_column(enum_column(PaymentStatus, "status"))
    amount_paise: Mapped[int]
    provider_order_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def receipt(self) -> str:
        """Our reference on the provider's order. It stays the same when a request is retried."""
        return self.id.hex


class PaymentEvent(Base):
    """A verified provider message. Only what is needed is kept, not the customer's details."""

    __tablename__ = "payment_events"
    __table_args__ = (
        CheckConstraint("(outcome IS NULL) = (processed_at IS NULL)", name="processed_together"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("uuidv7()"))
    provider_event_id: Mapped[str] = mapped_column(String(255), unique=True)
    event_type: Mapped[str] = mapped_column(String(100))
    payment_attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("payment_attempts.id"), index=True
    )
    provider_order_id: Mapped[str | None] = mapped_column(String(64))
    provider_payment_id: Mapped[str | None] = mapped_column(String(64))
    # As reported by the provider, so it can differ from the attempt's amount.
    amount_paise: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(String(10))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Both stay empty until processing has succeeded.
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[PaymentOutcome | None] = mapped_column(enum_column(PaymentOutcome, "outcome"))
