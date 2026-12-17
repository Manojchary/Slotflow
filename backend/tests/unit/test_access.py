"""Role and ownership rules, including every way they must say no."""

from uuid import uuid4

import pytest

from app.domain import access
from app.domain.errors import NotFoundError, PermissionDeniedError
from app.domain.users import Actor, Role, normalize_email

CUSTOMER = Actor(uuid4(), Role.CUSTOMER)
OTHER_CUSTOMER = Actor(uuid4(), Role.CUSTOMER)
OWNER = Actor(uuid4(), Role.OWNER)
OTHER_OWNER = Actor(uuid4(), Role.OWNER)
ADMIN = Actor(uuid4(), Role.ADMIN)


@pytest.mark.parametrize("actor", [OWNER, ADMIN])
def test_venue_can_be_managed_by_its_owner_and_admins(actor: Actor) -> None:
    access.ensure_can_manage_venue(actor, venue_owner_id=OWNER.id)


@pytest.mark.parametrize("actor", [OTHER_OWNER, CUSTOMER])
def test_venue_cannot_be_managed_by_anyone_else(actor: Actor) -> None:
    with pytest.raises(PermissionDeniedError):
        access.ensure_can_manage_venue(actor, venue_owner_id=OWNER.id)


def test_former_owner_loses_access_to_their_venue() -> None:
    demoted = Actor(OWNER.id, Role.CUSTOMER)
    with pytest.raises(PermissionDeniedError):
        access.ensure_can_manage_venue(demoted, venue_owner_id=OWNER.id)


@pytest.mark.parametrize("actor", [CUSTOMER, OWNER, ADMIN])
def test_booking_is_visible_to_its_customer_venue_owner_and_admins(actor: Actor) -> None:
    access.ensure_can_view_booking(actor, customer_id=CUSTOMER.id, venue_owner_id=OWNER.id)


@pytest.mark.parametrize("actor", [OTHER_CUSTOMER, OTHER_OWNER])
def test_booking_is_hidden_from_everyone_else(actor: Actor) -> None:
    with pytest.raises(NotFoundError):
        access.ensure_can_view_booking(actor, customer_id=CUSTOMER.id, venue_owner_id=OWNER.id)


@pytest.mark.parametrize("actor", [CUSTOMER, ADMIN])
def test_booking_can_be_cancelled_by_its_customer_and_admins(actor: Actor) -> None:
    access.ensure_can_cancel_booking(actor, customer_id=CUSTOMER.id)


@pytest.mark.parametrize("actor", [OTHER_CUSTOMER, OWNER])
def test_booking_cannot_be_cancelled_by_anyone_else(actor: Actor) -> None:
    with pytest.raises(NotFoundError):
        access.ensure_can_cancel_booking(actor, customer_id=CUSTOMER.id)


def test_email_normalization_ignores_case_and_outer_spaces() -> None:
    assert normalize_email("  Asha@Example.COM ") == "asha@example.com"
