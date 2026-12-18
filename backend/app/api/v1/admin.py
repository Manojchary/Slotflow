"""Platform oversight for administrators. Nothing here changes data.

Administrators manage a venue through the same endpoints as its owner.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, require_role
from app.api.v1.responses import ADMIN_ONLY, BAD_INPUT
from app.domain.users import Role
from app.repositories import admin_repository
from app.schemas.admin import AdminUserResponse, AdminVenueResponse, PaymentToReviewResponse
from app.schemas.common import Page, Pagination

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_role(Role.ADMIN))],
    responses={**BAD_INPUT, **ADMIN_ONLY},
)


class UserSearch(Pagination):
    email: str = Query(default="", max_length=254, pattern=r"^[^\x00]*$")


@router.get("/users")
def list_users(db: DbSession, search: Annotated[UserSearch, Query()]) -> Page[AdminUserResponse]:
    """Everyone with an account, or those whose email contains the given text."""
    users, total = admin_repository.list_users(
        db, email_part=search.email, limit=search.limit, offset=search.offset
    )
    return Page(items=[AdminUserResponse.model_validate(user) for user in users], total=total)


@router.get("/venues")
def list_venues(db: DbSession, page: Annotated[Pagination, Query()]) -> Page[AdminVenueResponse]:
    """Every venue, including hidden ones."""
    venues, total = admin_repository.list_venues(db, limit=page.limit, offset=page.offset)
    return Page(items=[AdminVenueResponse.model_validate(venue) for venue in venues], total=total)


@router.get("/payments-to-review")
def list_payments_to_review(
    db: DbSession, page: Annotated[Pagination, Query()]
) -> Page[PaymentToReviewResponse]:
    """Payments that did not confirm a booking, such as late ones. Newest first."""
    payments, total = admin_repository.list_payments_to_review(
        db, limit=page.limit, offset=page.offset
    )
    return Page(
        items=[PaymentToReviewResponse.model_validate(payment) for payment in payments],
        total=total,
    )
