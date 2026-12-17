"""Database tables. Import every model here so that migrations can see it."""

from app.infrastructure.models.slot import Slot, SlotStatus
from app.infrastructure.models.user import User
from app.infrastructure.models.venue import OpeningHours, Resource, Venue

__all__ = ["OpeningHours", "Resource", "Slot", "SlotStatus", "User", "Venue"]
