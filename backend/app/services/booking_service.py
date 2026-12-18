"""Holds, booking history and cancellation."""

import hashlib
import json
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.access import ensure_can_cancel_booking, ensure_can_view_booking
from app.domain.bookings import (
    BookingStatus,
    effective_status,
    ensure_can_cancel_now,
    hold_expiry,
)
from app.domain.errors import ConflictError, NotFoundError
from app.domain.schedules import local_date
from app.domain.users import Actor
from app.domain.venues import Status
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.celery_app import ExpiryQueue
from app.infrastructure.database import violated_constraint
from app.infrastructure.models import Booking, IdempotencyRecord, IdempotencyStatus, SlotStatus
from app.repositories import booking_repository, idempotency_repository, slot_repository
from app.services import venue_service

logger = logging.getLogger(__name__)

HOLD_SCOPE = "create_hold"


@dataclass(frozen=True, slots=True)
class BookingDetails:
    """A booking as its customer sees it. Holds store this to answer a retry identically."""

    id: UUID
    status: BookingStatus
    amount_paise: int
    expires_at: datetime
    created_at: datetime
    slot_id: UUID
    starts_at: datetime
    ends_at: datetime
    resource_id: UUID
    resource_name: str
    venue_id: UUID
    venue_name: str
    timezone: str


_stored_details = TypeAdapter(BookingDetails)


def create_hold(
    db: Session,
    actor: Actor,
    cache: AvailabilityCache,
    queue: ExpiryQueue,
    *,
    slot_id: UUID,
    idempotency_key: str,
) -> BookingDetails:
    """Reserve a slot for a few minutes. The whole decision is one PostgreSQL transaction.

    The outcome is stored with the key, whether the slot was held or refused. Other failures roll
    everything back, so the same key can be tried again.
    """
    request_hash = _fingerprint({"slot_id": str(slot_id)})
    record, is_new = idempotency_repository.claim(
        db, actor_id=actor.id, scope=HOLD_SCOPE, key=idempotency_key, request_hash=request_hash
    )
    if not is_new:
        return _replay(record, request_hash)

    try:
        booking = _hold_slot(db, actor, slot_id)
    except ConflictError as refusal:
        record.status = IdempotencyStatus.REFUSED
        record.response_body = {"code": refusal.code, "message": refusal.message}
        db.commit()
        raise

    details = _describe(booking, booking.status)
    record.status = IdempotencyStatus.SUCCEEDED
    record.response_body = _stored_details.dump_python(details, mode="json")
    db.commit()
    _forget_availability(cache, details)
    queue.expire_at(booking.id, booking.expires_at)
    logger.info("Slot %s held by user %s as booking %s", slot_id, actor.id, booking.id)
    return details


def _hold_slot(db: Session, actor: Actor, slot_id: UUID) -> Booking:
    # From here on, everyone else who wants this slot waits for this transaction to end.
    slot = slot_repository.lock(db, slot_id)
    if slot is None:
        raise NotFoundError("slot_not_found", "This time does not exist.")
    # Read the clock after waiting for the lock, not before.
    now = slot_repository.database_now(db)
    booking_repository.expire_overdue_holds(db, slot.id, now)

    resource = slot.resource
    if (
        slot.status is not SlotStatus.OPEN
        or slot.starts_at <= now
        or resource.status is not Status.ACTIVE
        or resource.venue.status is not Status.ACTIVE
        or booking_repository.has_active_booking(db, slot.id)
    ):
        raise _slot_unavailable()

    booking = Booking(
        user_id=actor.id,
        slot=slot,
        status=BookingStatus.HELD,
        expires_at=hold_expiry(now, slot.starts_at),
        amount_paise=resource.price_paise,
    )
    try:
        booking_repository.add(db, booking)
    except IntegrityError as exc:
        # Only this one violation means "someone else has the slot". Anything else is a fault.
        if violated_constraint(exc) == "uq_active_booking_per_slot":
            raise _slot_unavailable() from None
        raise
    return booking


def _slot_unavailable() -> ConflictError:
    return ConflictError("slot_unavailable", "This time is no longer available.")


def _fingerprint(payload: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _replay(record: IdempotencyRecord, request_hash: str) -> BookingDetails:
    if record.request_hash != request_hash:
        raise ConflictError(
            "idempotency_key_reused", "This idempotency key was used for a different request."
        )
    if record.response_body is None:
        raise RuntimeError(f"Idempotency record {record.id} was committed without an outcome")
    if record.status is IdempotencyStatus.REFUSED:
        raise ConflictError(record.response_body["code"], record.response_body["message"])
    return _stored_details.validate_python(record.response_body)


def list_own_bookings(
    db: Session, actor: Actor, *, limit: int, offset: int
) -> tuple[Sequence[BookingDetails], int]:
    bookings, total = booking_repository.list_of_user(db, actor.id, limit=limit, offset=offset)
    now = slot_repository.database_now(db)
    return [_describe(booking, _status_at(booking, now)) for booking in bookings], total


@dataclass(frozen=True, slots=True)
class VenueBooking(BookingDetails):
    customer_email: str


def list_venue_bookings(
    db: Session, actor: Actor, venue_id: UUID, *, past: bool, limit: int, offset: int
) -> tuple[list[VenueBooking], int]:
    """For the venue's owner and administrators."""
    venue_service.get_managed_venue(db, actor, venue_id)
    rows, total = booking_repository.list_of_venue(
        db, venue_id, past=past, limit=limit, offset=offset
    )
    now = slot_repository.database_now(db)
    bookings = [
        VenueBooking(**asdict(_describe(booking, _status_at(booking, now))), customer_email=email)
        for booking, email in rows
    ]
    return bookings, total


def get_booking(db: Session, actor: Actor, booking_id: UUID) -> BookingDetails:
    booking = _existing(booking_repository.get(db, booking_id))
    ensure_can_view_booking(
        actor,
        customer_id=booking.user_id,
        venue_owner_id=booking.slot.resource.venue.owner_id,
    )
    return _describe(booking, _status_at(booking, slot_repository.database_now(db)))


def cancel_booking(
    db: Session, actor: Actor, cache: AvailabilityCache, booking_id: UUID
) -> BookingDetails:
    """Cancel a confirmed booking that has not started. This does not refund anything."""
    booking = _existing(booking_repository.get(db, booking_id, lock=True))
    ensure_can_cancel_booking(actor, customer_id=booking.user_id)
    now = slot_repository.database_now(db)
    ensure_can_cancel_now(_status_at(booking, now), booking.slot.starts_at, now)
    booking.status = BookingStatus.CANCELLED
    db.commit()
    details = _describe(booking, booking.status)
    _forget_availability(cache, details)
    logger.info("Booking %s cancelled by user %s", booking.id, actor.id)
    return details


def _forget_availability(cache: AvailabilityCache, booking: BookingDetails) -> None:
    cache.forget(booking.resource_id, [local_date(booking.starts_at, booking.timezone)])


def _existing(booking: Booking | None) -> Booking:
    if booking is None:
        raise NotFoundError("booking_not_found", "Booking not found.")
    return booking


def _status_at(booking: Booking, now: datetime) -> BookingStatus:
    return effective_status(booking.status, booking.expires_at, now)


def _describe(booking: Booking, status: BookingStatus) -> BookingDetails:
    slot, resource = booking.slot, booking.slot.resource
    return BookingDetails(
        id=booking.id,
        status=status,
        amount_paise=booking.amount_paise,
        expires_at=booking.expires_at,
        created_at=booking.created_at,
        slot_id=slot.id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        resource_id=resource.id,
        resource_name=resource.name,
        venue_id=resource.venue.id,
        venue_name=resource.venue.name,
        timezone=resource.venue.timezone,
    )
