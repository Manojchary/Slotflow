from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise

import pytest

from app.domain.errors import InvalidInputError
from app.domain.schedules import (
    MIDNIGHT,
    OpeningPeriod,
    SlotTime,
    ensure_valid_week,
    generate_slots,
    start_of_day,
)

MONDAY, SATURDAY, SUNDAY = 0, 5, 6
HOUR = timedelta(hours=1)


def slots(
    *periods: OpeningPeriod,
    timezone: str = "Asia/Kolkata",
    duration: timedelta = HOUR,
    first_day: date,
    last_day: date | None = None,
) -> list[SlotTime]:
    return list(
        generate_slots(
            periods,
            timezone=timezone,
            duration=duration,
            first_day=first_day,
            last_day=last_day or first_day,
        )
    )


def starts(found: list[SlotTime]) -> list[str]:
    return [slot.starts_at.strftime("%d %H:%M") for slot in found]


def test_opening_hours_are_converted_from_venue_time_to_utc() -> None:
    # 5 January 2026 is a Monday. India is 5:30 ahead of UTC.
    found = slots(OpeningPeriod(MONDAY, time(9), time(12)), first_day=date(2026, 1, 5))
    assert starts(found) == ["05 03:30", "05 04:30", "05 05:30"]
    assert all(slot.starts_at.tzinfo is UTC for slot in found)


def test_weekday_is_the_venue_weekday_even_when_utc_is_on_another_day() -> None:
    found = slots(OpeningPeriod(MONDAY, time(1), time(2)), first_day=date(2026, 1, 5))
    assert starts(found) == ["04 19:30"]


def test_only_open_weekdays_have_slots() -> None:
    found = slots(
        OpeningPeriod(MONDAY, time(9), time(10)),
        first_day=date(2026, 1, 5),
        last_day=date(2026, 1, 18),
    )
    assert starts(found) == ["05 03:30", "12 03:30"]


def test_time_left_over_before_closing_is_not_a_slot() -> None:
    period = OpeningPeriod(MONDAY, time(9), time(10, 45))
    assert len(slots(period, first_day=date(2026, 1, 5))) == 1
    assert slots(period, duration=2 * HOUR, first_day=date(2026, 1, 5)) == []


def test_closing_at_midnight_reaches_the_end_of_the_day_and_continues_into_the_next() -> None:
    found = slots(
        OpeningPeriod(SATURDAY, time(22), MIDNIGHT),
        OpeningPeriod(SUNDAY, MIDNIGHT, time(1)),
        timezone="UTC",
        first_day=date(2026, 1, 10),
        last_day=date(2026, 1, 11),
    )
    assert starts(found) == ["10 22:00", "10 23:00", "11 00:00"]


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        pytest.param(date(2026, 3, 8), 23, id="clocks go forward"),
        pytest.param(date(2026, 11, 1), 25, id="clocks go back"),
        pytest.param(date(2026, 6, 7), 24, id="ordinary day"),
    ],
)
def test_clock_changes_keep_every_slot_at_full_length(day: date, expected: int) -> None:
    found = slots(
        OpeningPeriod(SUNDAY, MIDNIGHT, MIDNIGHT), timezone="America/New_York", first_day=day
    )
    assert len(found) == expected
    assert all(slot.ends_at - slot.starts_at == HOUR for slot in found)
    assert found[0].starts_at == start_of_day(day, "America/New_York")
    assert found[-1].ends_at == start_of_day(day + timedelta(days=1), "America/New_York")


def test_periods_pushed_together_by_a_clock_change_do_not_overlap() -> None:
    # 02:30 does not exist on this day. It becomes 03:30, after the next period opens.
    found = slots(
        OpeningPeriod(SUNDAY, time(1), time(2, 30)),
        OpeningPeriod(SUNDAY, time(3), time(5)),
        timezone="America/New_York",
        duration=timedelta(minutes=30),
        first_day=date(2026, 3, 8),
    )
    assert len(found) == len(set(found))
    for earlier, later in pairwise(found):
        assert earlier.ends_at <= later.starts_at


def test_valid_weeks_are_accepted() -> None:
    ensure_valid_week([])
    ensure_valid_week(
        [
            OpeningPeriod(MONDAY, time(14), MIDNIGHT),
            OpeningPeriod(MONDAY, time(9), time(14)),
            OpeningPeriod(SUNDAY, MIDNIGHT, MIDNIGHT),
        ]
    )


@pytest.mark.parametrize(
    ("periods", "code"),
    [
        ([(MONDAY, time(9), time(9))], "invalid_opening_hours"),
        ([(MONDAY, time(22), time(2))], "invalid_opening_hours"),
        (
            [(MONDAY, time(9), time(12)), (MONDAY, time(11), time(13))],
            "overlapping_opening_hours",
        ),
        (
            [(MONDAY, time(9), MIDNIGHT), (MONDAY, time(20), time(21))],
            "overlapping_opening_hours",
        ),
    ],
)
def test_invalid_weeks_are_rejected(periods: list[tuple[int, time, time]], code: str) -> None:
    with pytest.raises(InvalidInputError) as error:
        ensure_valid_week([OpeningPeriod(*period) for period in periods])
    assert error.value.code == code


def test_touching_slots_do_not_overlap() -> None:
    nine = datetime(2026, 1, 5, 9, tzinfo=UTC)
    assert not SlotTime(nine, nine + HOUR).overlaps(SlotTime(nine + HOUR, nine + 2 * HOUR))
    assert SlotTime(nine, nine + HOUR).overlaps(SlotTime(nine + HOUR / 2, nine + 2 * HOUR))
