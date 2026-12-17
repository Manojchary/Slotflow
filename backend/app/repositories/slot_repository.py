"""Slot queries. The calling service owns the transaction."""

from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.domain.schedules import SlotTime
from app.infrastructure.models import Booking, Slot, SlotStatus
from app.repositories import booking_repository


def database_now(db: Session) -> datetime:
    """The current time by the database clock, which every server shares."""
    now: datetime = db.scalars(select(func.clock_timestamp())).one()
    return now


def list_bookable(
    db: Session, resource_id: UUID, *, start: datetime, end: datetime
) -> Sequence[Slot]:
    """Slots a customer can still book that start in [start, end).

    This is only what to show. Creating a hold checks everything again under a lock.
    """
    return db.scalars(
        select(Slot)
        .where(
            Slot.resource_id == resource_id,
            Slot.status == SlotStatus.OPEN,
            Slot.starts_at >= start,
            Slot.starts_at < end,
            Slot.starts_at > func.clock_timestamp(),
            ~exists().where(Booking.slot_id == Slot.id, booking_repository.is_active()),
        )
        .order_by(Slot.starts_at)
    ).all()


def lock(db: Session, slot_id: UUID) -> Slot | None:
    """Lock one slot until the transaction ends."""
    return db.scalar(select(Slot).where(Slot.id == slot_id).with_for_update())


def lock_occupying_after(db: Session, resource_id: UUID, moment: datetime) -> Sequence[Slot]:
    """Lock the resource's open and retained slots that end after this moment."""
    return db.scalars(
        select(Slot)
        .where(
            Slot.resource_id == resource_id,
            Slot.status != SlotStatus.WITHDRAWN,
            Slot.ends_at > moment,
        )
        .order_by(Slot.starts_at)
        .with_for_update()
    ).all()


def set_status(db: Session, slot_ids: Collection[UUID], status: SlotStatus) -> None:
    if slot_ids:
        db.execute(update(Slot).where(Slot.id.in_(slot_ids)).values(status=status))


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
