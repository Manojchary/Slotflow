from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.bookings import BookingStatus
from app.infrastructure.database import Base
from app.infrastructure.models.columns import enum_column
from app.infrastructure.models.slot import Slot


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        # The final guard against double booking, whatever the application does.
        Index(
            "uq_active_booking_per_slot",
            "slot_id",
            unique=True,
            postgresql_where=text("status IN ('held', 'confirmed')"),
        ),
        Index("ix_bookings_user_history", "user_id", text("created_at DESC")),
        Index("ix_bookings_hold_expiry", "expires_at", postgresql_where=text("status = 'held'")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("uuidv7()"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    slot_id: Mapped[UUID] = mapped_column(ForeignKey("slots.id"), index=True)
    status: Mapped[BookingStatus] = mapped_column(enum_column(BookingStatus, "status"))
    # When a hold ends. It has no meaning once the booking is confirmed.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The price at the time of booking. Later price changes do not affect it.
    amount_paise: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    slot: Mapped[Slot] = relationship()
