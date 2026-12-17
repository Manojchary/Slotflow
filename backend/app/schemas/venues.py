from datetime import date, datetime, time
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.domain.schedules import OpeningPeriod
from app.domain.venues import Status
from app.schemas.common import Address, Name
from app.services.venue_service import ResourceDetails


def _check_wall_clock(value: time) -> time:
    if value.tzinfo is not None or value.second or value.microsecond:
        raise PydanticCustomError("wall_clock", "Use a time such as 09:30.")
    return value


WallClock = Annotated[time, AfterValidator(_check_wall_clock)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class VenueCreate(_Input):
    name: Name
    address: Address
    timezone: str = Field(max_length=64, examples=["Asia/Kolkata"])


class VenueUpdate(_Input):
    name: Name
    address: Address
    status: Status


class ResourceCreate(_Input):
    name: Name
    duration_minutes: int = Field(ge=15, le=1440, multiple_of=5)
    capacity: int = Field(ge=1, le=10_000)
    price_paise: int = Field(ge=100, le=100_000_000, description="Price per slot. Rs 1 is 100.")

    def details(self) -> ResourceDetails:
        return ResourceDetails(
            name=self.name,
            duration_minutes=self.duration_minutes,
            capacity=self.capacity,
            price_paise=self.price_paise,
        )


class ResourceUpdate(ResourceCreate):
    status: Status


class OpeningHoursItem(_Input):
    model_config = ConfigDict(from_attributes=True)

    weekday: int = Field(ge=0, le=6, description="0 is Monday.")
    opens_at: WallClock
    closes_at: WallClock = Field(description="00:00 means the end of the day.")


class OpeningHoursUpdate(_Input):
    periods: list[OpeningHoursItem] = Field(max_length=50)

    def to_domain(self) -> list[OpeningPeriod]:
        return [
            OpeningPeriod(period.weekday, period.opens_at, period.closes_at)
            for period in self.periods
        ]


class VenueResponse(_Output):
    id: UUID
    name: str
    address: str
    timezone: str


class ResourceResponse(_Output):
    id: UUID
    name: str
    duration_minutes: int
    capacity: int
    price_paise: int


class VenueWithResources(_Output):
    venue: VenueResponse
    resources: list[ResourceResponse]


class ResourceWithVenue(ResourceResponse):
    venue: VenueResponse


class OwnerVenueResponse(VenueResponse):
    status: Status


class OwnerResourceResponse(ResourceResponse):
    status: Status


class OwnerVenueWithResources(_Output):
    venue: OwnerVenueResponse
    resources: list[OwnerResourceResponse]


class OwnerResourceDetail(OwnerResourceResponse):
    venue: OwnerVenueResponse
    opening_hours: list[OpeningHoursItem]


class SlotResponse(_Output):
    id: UUID
    starts_at: datetime
    ends_at: datetime


class AvailabilityResponse(_Output):
    """Dates are in the venue's time zone. Slot times are in UTC."""

    timezone: str
    date_from: date
    date_to: date
    slots: list[SlotResponse]
