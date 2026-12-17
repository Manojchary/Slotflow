"""Venue and resource queries. The calling service owns the transaction."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.domain.venues import Status
from app.infrastructure.models import Resource, Venue


def get_venue(db: Session, venue_id: UUID) -> Venue | None:
    return db.get(Venue, venue_id)


def list_active_venues(db: Session, *, limit: int, offset: int) -> tuple[Sequence[Venue], int]:
    """Return one page and the total number of active venues."""
    active = Venue.status == Status.ACTIVE
    page = select(Venue).where(active).order_by(Venue.name, Venue.id).limit(limit).offset(offset)
    total = db.scalar(select(func.count()).select_from(Venue).where(active))
    return db.scalars(page).all(), total or 0


def list_venues_of(
    db: Session, owner_id: UUID, *, limit: int, offset: int
) -> tuple[Sequence[Venue], int]:
    owned = Venue.owner_id == owner_id
    page = select(Venue).where(owned).order_by(Venue.name, Venue.id).limit(limit).offset(offset)
    total = db.scalar(select(func.count()).select_from(Venue).where(owned))
    return db.scalars(page).all(), total or 0


def list_resources(db: Session, venue_id: UUID, *, active_only: bool) -> Sequence[Resource]:
    query = select(Resource).where(Resource.venue_id == venue_id)
    if active_only:
        query = query.where(Resource.status == Status.ACTIVE)
    return db.scalars(query.order_by(Resource.name, Resource.id)).all()


def get_resource(db: Session, resource_id: UUID, *, lock: bool = False) -> Resource | None:
    """Load a resource with its venue. A lock makes schedule changes happen one at a time."""
    query = select(Resource).where(Resource.id == resource_id).options(joinedload(Resource.venue))
    if lock:
        query = query.with_for_update(of=Resource).execution_options(populate_existing=True)
    return db.scalar(query)
