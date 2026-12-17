"""Slot queries. The calling service owns the transaction."""

from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.domain.schedules import SlotTime
from app.infrastructure.models import Slot, SlotStatus


def database_now(db: Session) -> datetime:
    """The current time by the database clock, which every server shares."""
    now: datetime = db.scalars(select(func.clock_timestamp())).one()
    return now


def list_bookable(
    db: Session, resource_id: UUID, *, start: datetime, end: datetime
) -> Sequence[Slot]:
    """Slots a customer can still book that start in [start, end).

    This is the only place that decides which slots are free. When bookings exist, it must also
    leave out slots that have an active hold or a confirmed booking.
    """
    return db.scalars(
        select(Slot)
        .where(
            Slot.resource_id == resource_id,
            Slot.status == SlotStatus.OPEN,
            Slot.starts_at >= start,
            Slot.starts_at < end,
            Slot.starts_at > func.clock_timestamp(),
        )
        .order_by(Slot.starts_at)
    ).all()


def list_open_ending_after(db: Session, resource_id: UUID, moment: datetime) -> Sequence[Slot]:
    return db.scalars(
        select(Slot).where(
            Slot.resource_id == resource_id,
            Slot.status == SlotStatus.OPEN,
            Slot.ends_at > moment,
        )
    ).all()


def withdraw(db: Session, slot_ids: Collection[UUID]) -> None:
    if slot_ids:
        db.execute(update(Slot).where(Slot.id.in_(slot_ids)).values(status=SlotStatus.WITHDRAWN))


def open_slots(db: Session, resource_id: UUID, times: Collection[SlotTime]) -> None:
    """Create slots, or reopen the ones that were withdrawn earlier."""
    if not times:
        return
    statement = insert(Slot).on_conflict_do_update(
        constraint="uq_slots_resource_time", set_={"status": SlotStatus.OPEN}
    )
    db.execute(
        statement,
        [
            {"resource_id": resource_id, "starts_at": time.starts_at, "ends_at": time.ends_at}
            for time in times
        ],
    )
