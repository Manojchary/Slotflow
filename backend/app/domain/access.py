"""Who may do what to which object.

Venues are public, so refusing a change to one is a plain "not permitted". Bookings are
private, so other people's bookings look as if they do not exist.
"""

from uuid import UUID

from app.domain.errors import NotFoundError, PermissionDeniedError
from app.domain.users import Actor, Role


def ensure_role(actor: Actor, *allowed: Role) -> None:
    if actor.role not in allowed:
        raise PermissionDeniedError("forbidden", "You do not have permission to do this.")


def _runs_venue(actor: Actor, venue_owner_id: UUID) -> bool:
    if actor.role is Role.ADMIN:
        return True
    return actor.role is Role.OWNER and actor.id == venue_owner_id


def ensure_can_manage_venue(actor: Actor, *, venue_owner_id: UUID) -> None:
    """Covers the venue, its resources and its schedules."""
    if not _runs_venue(actor, venue_owner_id):
        raise PermissionDeniedError("forbidden", "You do not have permission to do this.")


def ensure_can_view_booking(actor: Actor, *, customer_id: UUID, venue_owner_id: UUID) -> None:
    if actor.id != customer_id and not _runs_venue(actor, venue_owner_id):
        raise NotFoundError("booking_not_found", "Booking not found.")


def ensure_can_cancel_booking(actor: Actor, *, customer_id: UUID) -> None:
    """Only the customer who booked, or an admin. Whether it is too late is a booking rule."""
    if actor.id != customer_id and actor.role is not Role.ADMIN:
        raise NotFoundError("booking_not_found", "Booking not found.")
