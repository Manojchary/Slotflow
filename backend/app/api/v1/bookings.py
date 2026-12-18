from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, status

from app.api.deps import Cache, CurrentActor, DbSession, Limiter, Payments, Queue
from app.api.rate_limits import limit_holds
from app.api.v1.responses import (
    BAD_INPUT,
    CONFLICT,
    CSRF,
    NOT_FOUND,
    NOT_LOGGED_IN,
    TOO_MANY,
    UNAVAILABLE,
)
from app.infrastructure.models import PaymentAttempt
from app.schemas.bookings import BookingResponse, HoldCreate
from app.schemas.common import Page, Pagination
from app.schemas.payments import CheckoutResponse, PaymentResponse
from app.services import booking_service, payment_service
from app.services.booking_service import BookingDetails
from app.services.payment_service import Checkout

router = APIRouter(
    prefix="/bookings", tags=["bookings"], responses={**BAD_INPUT, **NOT_LOGGED_IN, **CSRF}
)

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=255,
        pattern=r"^[\x21-\x7e]+$",
        description="A new random value for each attempt, reused only to retry that attempt.",
    ),
]


@router.post(
    "/holds",
    status_code=status.HTTP_201_CREATED,
    response_model=BookingResponse,
    responses={**NOT_FOUND, **CONFLICT, **TOO_MANY},
)
def create_hold(
    payload: HoldCreate,
    idempotency_key: IdempotencyKey,
    db: DbSession,
    actor: CurrentActor,
    cache: Cache,
    queue: Queue,
    limiter: Limiter,
) -> BookingDetails:
    """Hold a slot for 5 minutes, or until it starts if that is sooner.

    Repeating a request with the same key and slot returns the original answer, whether it was a
    hold or a 409. Using the key for another slot returns 409.
    """
    limit_holds(limiter, actor.id)
    return booking_service.create_hold(
        db, actor, cache, queue, slot_id=payload.slot_id, idempotency_key=idempotency_key
    )


@router.get("/me")
def list_own_bookings(
    db: DbSession, actor: CurrentActor, page: Annotated[Pagination, Query()]
) -> Page[BookingResponse]:
    """The logged-in user's bookings, newest first."""
    bookings, total = booking_service.list_own_bookings(
        db, actor, limit=page.limit, offset=page.offset
    )
    return Page(
        items=[BookingResponse.model_validate(booking) for booking in bookings], total=total
    )


@router.get("/{booking_id}", response_model=BookingResponse, responses=NOT_FOUND)
def get_booking(booking_id: UUID, db: DbSession, actor: CurrentActor) -> BookingDetails:
    """For the customer who booked, the venue's owner and administrators."""
    return booking_service.get_booking(db, actor, booking_id)


@router.post(
    "/{booking_id}/cancel", response_model=BookingResponse, responses={**NOT_FOUND, **CONFLICT}
)
def cancel_booking(
    booking_id: UUID, db: DbSession, actor: CurrentActor, cache: Cache
) -> BookingDetails:
    """Cancel a confirmed booking before it starts. For the customer who booked, or an admin."""
    return booking_service.cancel_booking(db, actor, cache, booking_id)


@router.post(
    "/{booking_id}/payment",
    response_model=CheckoutResponse,
    responses={**NOT_FOUND, **CONFLICT, **UNAVAILABLE},
)
def start_payment(
    booking_id: UUID, db: DbSession, actor: CurrentActor, payments: Payments
) -> Checkout:
    """Create a Razorpay order for your own hold. Repeating this returns the same order."""
    return payment_service.start_payment(db, actor, payments, booking_id)


@router.get("/{booking_id}/payment", response_model=PaymentResponse, responses=NOT_FOUND)
def get_payment(booking_id: UUID, db: DbSession, actor: CurrentActor) -> PaymentAttempt:
    """The payment's state. After Checkout closes, ask here until it is no longer `open`."""
    return payment_service.get_payment(db, actor, booking_id)
