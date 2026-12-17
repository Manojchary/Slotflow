"""Venue and resource rules."""

from enum import StrEnum
from functools import lru_cache
from zoneinfo import available_timezones

from app.domain.errors import InvalidInputError


class Status(StrEnum):
    """Inactive venues and resources are hidden from customers. Nothing is ever deleted."""

    ACTIVE = "active"
    INACTIVE = "inactive"


@lru_cache
def timezone_names() -> list[str]:
    """IANA names such as `Asia/Kolkata`."""
    return sorted(name for name in available_timezones() if "/" in name or name == "UTC")


def ensure_timezone(name: str) -> None:
    if name not in timezone_names():
        raise InvalidInputError("invalid_timezone", "Choose a time zone from the list.")
