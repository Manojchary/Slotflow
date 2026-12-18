"""Venue management, for the venue's owner and administrators."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import Cache, CurrentActor, DbSession
from app.api.v1.responses import BAD_INPUT, NOT_FOUND, OWNER_ONLY
from app.infrastructure.models import Resource, Venue
from app.schemas.bookings import VenueBookingResponse
from app.schemas.common import Page, Pagination
from app.schemas.venues import (
    OpeningHoursUpdate,
    OwnerResourceDetail,
    OwnerVenueResponse,
    OwnerVenueWithResources,
    ResourceCreate,
    ResourceUpdate,
    VenueCreate,
    VenueUpdate,
)
from app.services import booking_service, schedule_service, venue_service

router = APIRouter(tags=["owner"], responses={**BAD_INPUT, **OWNER_ONLY})


@router.get("/owner/venues")
def list_own_venues(
    db: DbSession, actor: CurrentActor, page: Annotated[Pagination, Query()]
) -> Page[OwnerVenueResponse]:
    """The venues that belong to the logged-in user, including inactive ones."""
    venues, total = venue_service.list_own_venues(db, actor, limit=page.limit, offset=page.offset)
    return Page(items=[OwnerVenueResponse.model_validate(venue) for venue in venues], total=total)


@router.post(
    "/owner/venues", status_code=status.HTTP_201_CREATED, response_model=OwnerVenueResponse
)
def create_venue(payload: VenueCreate, db: DbSession, actor: CurrentActor) -> Venue:
    return venue_service.create_venue(
        db, actor, name=payload.name, address=payload.address, timezone=payload.timezone
    )


@router.get("/owner/venues/{venue_id}", responses=NOT_FOUND)
def get_managed_venue(
    venue_id: UUID, db: DbSession, actor: CurrentActor
) -> OwnerVenueWithResources:
    venue, resources = venue_service.get_managed_venue(db, actor, venue_id)
    return OwnerVenueWithResources.model_validate({"venue": venue, "resources": resources})


class VenueBookingFilter(Pagination):
    past: bool = False


@router.get("/owner/venues/{venue_id}/bookings", responses=NOT_FOUND)
def list_venue_bookings(
    venue_id: UUID,
    db: DbSession,
    actor: CurrentActor,
    page: Annotated[VenueBookingFilter, Query()],
) -> Page[VenueBookingResponse]:
    """Current and future bookings, soonest first. With `past`, earlier ones, latest first."""
    bookings, total = booking_service.list_venue_bookings(
        db, actor, venue_id, past=page.past, limit=page.limit, offset=page.offset
    )
    return Page(
        items=[VenueBookingResponse.model_validate(booking) for booking in bookings], total=total
    )


@router.put("/owner/venues/{venue_id}", response_model=OwnerVenueResponse, responses=NOT_FOUND)
def update_venue(venue_id: UUID, payload: VenueUpdate, db: DbSession, actor: CurrentActor) -> Venue:
    """Set `status` to `inactive` to hide the venue and everything in it."""
    return venue_service.update_venue(
        db, actor, venue_id, name=payload.name, address=payload.address, status=payload.status
    )


@router.post(
    "/venues/{venue_id}/resources",
    status_code=status.HTTP_201_CREATED,
    response_model=OwnerResourceDetail,
    responses=NOT_FOUND,
)
def create_resource(
    venue_id: UUID, payload: ResourceCreate, db: DbSession, actor: CurrentActor
) -> Resource:
    """Add a court, room, desk or service. It has no slots until it has opening hours."""
    return venue_service.create_resource(db, actor, venue_id, payload.details())


@router.get(
    "/owner/resources/{resource_id}", response_model=OwnerResourceDetail, responses=NOT_FOUND
)
def get_managed_resource(resource_id: UUID, db: DbSession, actor: CurrentActor) -> Resource:
    return venue_service.get_managed_resource(db, actor, resource_id)


@router.put(
    "/owner/resources/{resource_id}", response_model=OwnerResourceDetail, responses=NOT_FOUND
)
def update_resource(
    resource_id: UUID, payload: ResourceUpdate, db: DbSession, actor: CurrentActor, cache: Cache
) -> Resource:
    """Changing the duration replaces the resource's future slots."""
    return schedule_service.update_resource(
        db, actor, cache, resource_id, payload.details(), status=payload.status
    )


@router.put(
    "/owner/resources/{resource_id}/opening-hours",
    response_model=OwnerResourceDetail,
    responses=NOT_FOUND,
)
def set_opening_hours(
    resource_id: UUID,
    payload: OpeningHoursUpdate,
    db: DbSession,
    actor: CurrentActor,
    cache: Cache,
) -> Resource:
    """Replace the whole week. An empty list closes the resource."""
    return schedule_service.set_opening_hours(db, actor, cache, resource_id, payload.to_domain())
