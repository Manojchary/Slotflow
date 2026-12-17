"""Opening hours, slot creation and availability."""

import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.domain.errors import InvalidInputError
from app.domain.schedules import (
    BOOKING_WINDOW_DAYS,
    FreeSlot,
    OpeningPeriod,
    SlotTime,
    ensure_valid_week,
    generate_slots,
    local_date,
    start_of_day,
)
from app.domain.users import Actor
from app.domain.venues import Status
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.models import OpeningHours, Resource, SlotStatus
from app.repositories import booking_repository, slot_repository, venue_repository
from app.services import venue_service

logger = logging.getLogger(__name__)

MAX_RANGE_DAYS = 31


@dataclass(frozen=True, slots=True)
class Availability:
    timezone: str
    date_from: date
    date_to: date
    slots: Sequence[FreeSlot]


def set_opening_hours(
    db: Session,
    actor: Actor,
    cache: AvailabilityCache,
    resource_id: UUID,
    periods: Collection[OpeningPeriod],
) -> Resource:
    """Replace the whole week, and bring the slots in line with it."""
    ensure_valid_week(periods)
    resource = venue_service.get_managed_resource(db, actor, resource_id, lock=True)
    # Remove the old rows first, because a new one may reuse the same day and opening time.
    resource.opening_hours.clear()
    db.flush()
    resource.opening_hours.extend(
        OpeningHours(weekday=period.weekday, opens_at=period.opens_at, closes_at=period.closes_at)
        for period in sorted(periods, key=lambda period: (period.weekday, period.opens_at))
    )
    now = slot_repository.database_now(db)
    update_slots(db, resource, now)
    db.commit()
    _forget_availability(cache, resource, now)
    logger.info("Opening hours of resource %s changed by user %s", resource.id, actor.id)
    return resource


def update_resource(
    db: Session,
    actor: Actor,
    cache: AvailabilityCache,
    resource_id: UUID,
    details: venue_service.ResourceDetails,
    *,
    status: Status,
) -> Resource:
    """Update a resource. A new slot length replaces its future slots."""
    resource = venue_service.get_managed_resource(db, actor, resource_id, lock=True)
    duration_changed = resource.duration_minutes != details.duration_minutes
    resource.name = details.name
    resource.duration_minutes = details.duration_minutes
    resource.capacity = details.capacity
    resource.price_paise = details.price_paise
    resource.status = status
    now = slot_repository.database_now(db)
    if duration_changed:
        update_slots(db, resource, now)
    db.commit()
    if duration_changed:
        _forget_availability(cache, resource, now)
    logger.info("Resource %s updated by user %s", resource.id, actor.id)
    return resource


def update_slots(db: Session, resource: Resource, now: datetime) -> None:
    """Make future slots match the schedule. The caller must have locked the resource."""
    timezone = resource.venue.timezone
    today = local_date(now, timezone)
    last_day = today + timedelta(days=BOOKING_WINDOW_DAYS)
    wanted = {
        slot
        for slot in generate_slots(
            [
                OpeningPeriod(hours.weekday, hours.opens_at, hours.closes_at)
                for hours in resource.opening_hours
            ],
            timezone=timezone,
            duration=timedelta(minutes=resource.duration_minutes),
            first_day=today,
            last_day=last_day,
        )
        if slot.starts_at > now
    }

    # Lock first and look for bookings second. A hold needs the same lock, so it is either
    # finished and visible here, or it waits and then sees the changed slot.
    slots = slot_repository.lock_occupying_after(db, resource.id, now)
    already_open = {
        SlotTime(slot.starts_at, slot.ends_at) for slot in slots if slot.status is SlotStatus.OPEN
    }
    unwanted = [slot for slot in slots if SlotTime(slot.starts_at, slot.ends_at) not in wanted]
    booked = booking_repository.slots_with_active_booking(db, [slot.id for slot in unwanted])
    # Booked and running slots keep their time, so new slots must fit around them.
    retained = [slot for slot in unwanted if slot.id in booked or slot.starts_at <= now]
    retained_times = [SlotTime(slot.starts_at, slot.ends_at) for slot in retained]
    retained_ids = {slot.id for slot in retained}
    withdrawn_ids = {slot.id for slot in unwanted} - retained_ids

    slot_repository.set_status(db, retained_ids, SlotStatus.RETAINED)
    slot_repository.set_status(db, withdrawn_ids, SlotStatus.WITHDRAWN)
    slot_repository.open_slots(
        db,
        resource.id,
        sorted(
            slot
            for slot in wanted - already_open
            if not any(slot.overlaps(other) for other in retained_times)
        ),
    )
    resource.slots_created_through = last_day


def get_availability(
    db: Session,
    cache: AvailabilityCache,
    resource_id: UUID,
    *,
    date_from: date | None,
    date_to: date | None,
) -> Availability:
    """Bookable slots between two dates (inclusive) in the venue's time zone.

    The resource itself is always read from PostgreSQL, so hiding it works at once. The slots may
    come from the cache.
    """
    resource = venue_service.get_public_resource(db, resource_id)
    timezone = resource.venue.timezone
    now = slot_repository.database_now(db)
    today = local_date(now, timezone)
    last_day = today + timedelta(days=BOOKING_WINDOW_DAYS)

    first = date_from or today
    last = date_to or first
    if last < first:
        raise InvalidInputError("invalid_date_range", "The end date is before the start date.")
    if (last - first).days >= MAX_RANGE_DAYS:
        raise InvalidInputError(
            "invalid_date_range", f"Choose at most {MAX_RANGE_DAYS} days at a time."
        )

    _extend_slots(db, cache, resource, last_day)
    slots: list[FreeSlot] = []
    # Staying inside the booking window also keeps the date arithmetic within range.
    if first <= last_day and last >= today:
        days = _days(max(first, today), min(last, last_day))
        by_day = cache.get(resource.id, days)
        missing = [day for day in days if day not in by_day]
        if missing:
            fresh = _read_free_slots(db, resource, missing[0], missing[-1])
            cache.put(resource.id, fresh)
            by_day |= fresh
        # A cached slot may have started since it was stored.
        slots = [slot for day in days for slot in by_day[day] if slot.starts_at > now]
    return Availability(timezone=timezone, date_from=first, date_to=last, slots=slots)


def _read_free_slots(
    db: Session, resource: Resource, first: date, last: date
) -> dict[date, list[FreeSlot]]:
    timezone = resource.venue.timezone
    by_day: dict[date, list[FreeSlot]] = {day: [] for day in _days(first, last)}
    for slot in slot_repository.list_bookable(
        db,
        resource.id,
        start=start_of_day(first, timezone),
        end=start_of_day(last + timedelta(days=1), timezone),
    ):
        by_day[local_date(slot.starts_at, timezone)].append(
            FreeSlot(slot.id, slot.starts_at, slot.ends_at)
        )
    return by_day


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def _forget_availability(cache: AvailabilityCache, resource: Resource, now: datetime) -> None:
    """Drop the whole booking window, because a schedule change can affect every day of it."""
    today = local_date(now, resource.venue.timezone)
    cache.forget(resource.id, _days(today, today + timedelta(days=BOOKING_WINDOW_DAYS)))


def _extend_slots(
    db: Session, cache: AvailabilityCache, resource: Resource, last_day: date
) -> None:
    """Create the slots for days that have newly entered the booking window.

    This writes at most once per resource per day, so it needs no scheduler.
    """

    def is_current() -> bool:
        through = resource.slots_created_through
        return through is not None and through >= last_day

    if is_current():
        return
    venue_repository.get_resource(db, resource.id, lock=True)
    # Another request may have done the work while this one waited for the lock.
    if is_current():
        db.commit()
        return
    now = slot_repository.database_now(db)
    update_slots(db, resource, now)
    db.commit()
    _forget_availability(cache, resource, now)
