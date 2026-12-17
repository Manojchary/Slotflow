"""Opening hours, and the time slots that follow from them.

Opening hours are wall-clock times in the venue's time zone. Slots are exact moments in UTC.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from uuid import UUID
from zoneinfo import ZoneInfo

from app.domain.errors import InvalidInputError

# Customers can see and book slots from today up to this many days ahead.
BOOKING_WINDOW_DAYS = 30
MIDNIGHT = time(0)


@dataclass(frozen=True, slots=True)
class OpeningPeriod:
    """One open period on a weekday (0 is Monday). Closing at 00:00 means the end of that day."""

    weekday: int
    opens_at: time
    closes_at: time


@dataclass(frozen=True, slots=True, order=True)
class SlotTime:
    starts_at: datetime
    ends_at: datetime

    def overlaps(self, other: "SlotTime") -> bool:
        return self.starts_at < other.ends_at and other.starts_at < self.ends_at


@dataclass(frozen=True, slots=True)
class FreeSlot:
    """A slot that a customer can book."""

    id: UUID
    starts_at: datetime
    ends_at: datetime


def ensure_valid_week(periods: Iterable[OpeningPeriod]) -> None:
    ordered = sorted(periods, key=lambda period: (period.weekday, period.opens_at))
    for period in ordered:
        if period.closes_at != MIDNIGHT and period.closes_at <= period.opens_at:
            raise InvalidInputError(
                "invalid_opening_hours",
                "Closing time must be after opening time. To stay open past midnight, "
                "close at 00:00 and add the remaining hours to the next day.",
            )
    for earlier, later in pairwise(ordered):
        if earlier.weekday == later.weekday and (
            earlier.closes_at == MIDNIGHT or later.opens_at < earlier.closes_at
        ):
            raise InvalidInputError(
                "overlapping_opening_hours", "Opening hours on the same day must not overlap."
            )


def local_date(moment: datetime, timezone: str) -> date:
    return moment.astimezone(ZoneInfo(timezone)).date()


def start_of_day(day: date, timezone: str) -> datetime:
    return _to_utc(day, MIDNIGHT, ZoneInfo(timezone))


def _to_utc(day: date, wall_clock: time, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, wall_clock, tzinfo=zone).astimezone(UTC)


def generate_slots(
    periods: Iterable[OpeningPeriod],
    *,
    timezone: str,
    duration: timedelta,
    first_day: date,
    last_day: date,
) -> Iterator[SlotTime]:
    """Fill each open period with back-to-back slots. Time left over at the end stays unused.

    Counting in UTC keeps every slot at its full length when clocks change: a period that loses
    an hour has fewer slots, and one that gains an hour has more.
    """
    zone = ZoneInfo(timezone)
    ordered = sorted(periods, key=lambda period: (period.weekday, period.opens_at))
    previous_end = datetime.min.replace(tzinfo=UTC)
    for offset in range((last_day - first_day).days + 1):
        day = first_day + timedelta(days=offset)
        for period in ordered:
            if period.weekday != day.weekday():
                continue
            closing_day = day + timedelta(days=1) if period.closes_at == MIDNIGHT else day
            closes = _to_utc(closing_day, period.closes_at, zone)
            # A clock change can push one period's end past the next one's start.
            start = max(_to_utc(day, period.opens_at, zone), previous_end)
            while start + duration <= closes:
                yield SlotTime(start, start + duration)
                start += duration
                previous_end = start
