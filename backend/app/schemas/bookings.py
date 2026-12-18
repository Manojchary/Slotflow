from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.bookings import BookingStatus


class HoldCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_id: UUID


class BookingResponse(BaseModel):
    """Times are in UTC. `timezone` is the venue's time zone, for display."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: BookingStatus
    amount_paise: int
    expires_at: datetime = Field(description="When a hold ends. Ignore it for other statuses.")
    created_at: datetime
    slot_id: UUID
    starts_at: datetime
    ends_at: datetime
    resource_id: UUID
    resource_name: str
    venue_id: UUID
    venue_name: str
    timezone: str


class VenueBookingResponse(BookingResponse):
    """What the venue sees. The email lets the owner recognise or contact the customer."""

    customer_email: str
