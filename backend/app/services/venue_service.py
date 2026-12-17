"""Venue and resource management, and what customers can browse."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.domain.access import ensure_can_manage_venue, ensure_role
from app.domain.errors import NotFoundError
from app.domain.users import Actor, Role
from app.domain.venues import Status, ensure_timezone
from app.infrastructure.models import Resource, Venue
from app.repositories import venue_repository

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ResourceDetails:
    name: str
    duration_minutes: int
    capacity: int
    price_paise: int


# What customers see


def get_public_venue(db: Session, venue_id: UUID) -> tuple[Venue, Sequence[Resource]]:
    venue = venue_repository.get_venue(db, venue_id)
    if venue is None or venue.status is not Status.ACTIVE:
        raise NotFoundError("venue_not_found", "Venue not found.")
    return venue, venue_repository.list_resources(db, venue.id, active_only=True)


def get_public_resource(db: Session, resource_id: UUID) -> Resource:
    """A resource is visible only while both it and its venue are active."""
    resource = venue_repository.get_resource(db, resource_id)
    if (
        resource is None
        or resource.status is not Status.ACTIVE
        or resource.venue.status is not Status.ACTIVE
    ):
        raise NotFoundError("resource_not_found", "Resource not found.")
    return resource


# What owners manage


def create_venue(db: Session, actor: Actor, *, name: str, address: str, timezone: str) -> Venue:
    ensure_role(actor, Role.OWNER, Role.ADMIN)
    ensure_timezone(timezone)
    venue = Venue(
        owner_id=actor.id, name=name, address=address, timezone=timezone, status=Status.ACTIVE
    )
    db.add(venue)
    db.commit()
    logger.info("Venue %s created by user %s", venue.id, actor.id)
    return venue


def list_own_venues(
    db: Session, actor: Actor, *, limit: int, offset: int
) -> tuple[Sequence[Venue], int]:
    ensure_role(actor, Role.OWNER, Role.ADMIN)
    return venue_repository.list_venues_of(db, actor.id, limit=limit, offset=offset)


def get_managed_venue(
    db: Session, actor: Actor, venue_id: UUID
) -> tuple[Venue, Sequence[Resource]]:
    venue = _managed_venue(db, actor, venue_id)
    return venue, venue_repository.list_resources(db, venue.id, active_only=False)


def update_venue(
    db: Session, actor: Actor, venue_id: UUID, *, name: str, address: str, status: Status
) -> Venue:
    """The time zone is fixed, because changing it would move every slot."""
    venue = _managed_venue(db, actor, venue_id)
    venue.name, venue.address, venue.status = name, address, status
    db.commit()
    logger.info("Venue %s updated by user %s", venue.id, actor.id)
    return venue


def create_resource(
    db: Session, actor: Actor, venue_id: UUID, details: ResourceDetails
) -> Resource:
    venue = _managed_venue(db, actor, venue_id)
    resource = Resource(
        venue=venue,
        name=details.name,
        duration_minutes=details.duration_minutes,
        capacity=details.capacity,
        price_paise=details.price_paise,
        status=Status.ACTIVE,
    )
    db.add(resource)
    db.commit()
    logger.info("Resource %s created by user %s", resource.id, actor.id)
    return resource


def get_managed_resource(
    db: Session, actor: Actor, resource_id: UUID, *, lock: bool = False
) -> Resource:
    resource = venue_repository.get_resource(db, resource_id, lock=lock)
    if resource is None:
        raise NotFoundError("resource_not_found", "Resource not found.")
    ensure_can_manage_venue(actor, venue_owner_id=resource.venue.owner_id)
    return resource


def _managed_venue(db: Session, actor: Actor, venue_id: UUID) -> Venue:
    venue = venue_repository.get_venue(db, venue_id)
    if venue is None:
        raise NotFoundError("venue_not_found", "Venue not found.")
    ensure_can_manage_venue(actor, venue_owner_id=venue.owner_id)
    return venue
