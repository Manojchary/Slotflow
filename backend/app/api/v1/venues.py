"""Public browsing. None of these endpoints needs a login."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import Cache, DbSession
from app.api.v1.responses import BAD_INPUT, NOT_FOUND
from app.domain.venues import timezone_names
from app.infrastructure.models import Resource
from app.repositories import venue_repository
from app.schemas.common import Page, Pagination
from app.schemas.venues import (
    AvailabilityResponse,
    ResourceWithVenue,
    VenueResponse,
    VenueWithResources,
)
from app.services import schedule_service, venue_service

router = APIRouter(tags=["venues"], responses=BAD_INPUT)


@router.get("/timezones")
def list_timezones() -> list[str]:
    """The time zone names that a venue can use."""
    return timezone_names()


@router.get("/venues")
def list_venues(db: DbSession, page: Annotated[Pagination, Query()]) -> Page[VenueResponse]:
    """Active venues in alphabetical order."""
    venues, total = venue_repository.list_active_venues(db, limit=page.limit, offset=page.offset)
    return Page(items=[VenueResponse.model_validate(venue) for venue in venues], total=total)


@router.get("/venues/{venue_id}", responses=NOT_FOUND)
def get_venue(venue_id: UUID, db: DbSession) -> VenueWithResources:
    """An active venue with its active resources."""
    venue, resources = venue_service.get_public_venue(db, venue_id)
    return VenueWithResources.model_validate({"venue": venue, "resources": resources})


@router.get("/resources/{resource_id}", response_model=ResourceWithVenue, responses=NOT_FOUND)
def get_resource(resource_id: UUID, db: DbSession) -> Resource:
    return venue_service.get_public_resource(db, resource_id)


@router.get("/resources/{resource_id}/availability", responses=NOT_FOUND)
def get_availability(
    resource_id: UUID,
    db: DbSession,
    cache: Cache,
    date_from: Annotated[date | None, Query(description="Defaults to today.")] = None,
    date_to: Annotated[date | None, Query(description="Defaults to `date_from`.")] = None,
) -> AvailabilityResponse:
    """Slots that can be booked now. Both dates are included, in the venue's time zone.

    The answer can be a few seconds old. Creating a hold always checks the current state.
    A request covers at most 31 days. Slots exist up to 30 days ahead.
    """
    availability = schedule_service.get_availability(
        db, cache, resource_id, date_from=date_from, date_to=date_to
    )
    return AvailabilityResponse.model_validate(availability)
