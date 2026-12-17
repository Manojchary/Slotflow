from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.database import Base
from app.infrastructure.models.columns import enum_column
from app.infrastructure.models.venue import Resource


class SlotStatus(StrEnum):
    """How the slot relates to the current schedule. This does not say if it can be booked."""

    OPEN = "open"
    # No longer in the schedule, but its time stays occupied because of a booking.
    RETAINED = "retained"
    WITHDRAWN = "withdrawn"


class Slot(Base):
    """A bookable time. Rows are never deleted, so bookings can always refer to them."""

    __tablename__ = "slots"
    __table_args__ = (
        # Also serves the lookup of a resource's slots by time.
        UniqueConstraint("resource_id", "starts_at", "ends_at", name="uq_slots_resource_time"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        ExcludeConstraint(
            ("resource_id", "="),
            (text("tstzrange(starts_at, ends_at)"), "&&"),
            where=text("status IN ('open', 'retained')"),
            using="gist",
            name="ex_slots_no_overlap",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("uuidv7()"))
    resource_id: Mapped[UUID] = mapped_column(ForeignKey("resources.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[SlotStatus] = mapped_column(
        enum_column(SlotStatus, "status"), server_default=SlotStatus.OPEN.value
    )

    resource: Mapped[Resource] = relationship()
