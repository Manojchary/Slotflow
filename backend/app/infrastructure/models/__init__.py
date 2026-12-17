"""Database tables. Import every model here so that migrations can see it."""

from app.infrastructure.models.booking import Booking
from app.infrastructure.models.idempotency import IdempotencyRecord, IdempotencyStatus
from app.infrastructure.models.payment import PaymentAttempt, PaymentEvent
from app.infrastructure.models.slot import Slot, SlotStatus
from app.infrastructure.models.user import User
from app.infrastructure.models.venue import OpeningHours, Resource, Venue

__all__ = [
    "Booking",
    "IdempotencyRecord",
    "IdempotencyStatus",
    "OpeningHours",
    "PaymentAttempt",
    "PaymentEvent",
    "Resource",
    "Slot",
    "SlotStatus",
    "User",
    "Venue",
]
