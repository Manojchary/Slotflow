"""The public endpoint that Razorpay calls. Its signature replaces the login and CSRF checks."""

import logging
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError

from app.api.deps import Cache, DbSession, Payments
from app.api.v1.responses import BAD_INPUT, BAD_SIGNATURE, UNAVAILABLE
from app.domain.errors import AuthenticationError
from app.domain.payments import CapturedPayment
from app.schemas.payments import RazorpayCapturedEvent, RazorpayEvent, WebhookResponse
from app.services import payment_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/payments", tags=["payments"])

MAX_BODY_BYTES = 256 * 1024
# Razorpay sends both for one payment. Whichever arrives first has the effect.
CAPTURED_EVENTS = {"payment.captured", "order.paid"}


@dataclass(frozen=True, slots=True)
class VerifiedEvent:
    id: str
    type: str
    payment: CapturedPayment | None


async def verified_event(
    request: Request,
    payments: Payments,
    signature: Annotated[str, Header(alias="X-Razorpay-Signature", max_length=200)],
    event_id: Annotated[str, Header(alias="X-Razorpay-Event-Id", min_length=1, max_length=255)],
) -> VerifiedEvent:
    """Check the signature over the exact bytes received, and only then look at the content."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "The request is too large.")
    if not payments.is_authentic(bytes(body), signature):
        logger.warning("Refused a Razorpay webhook with an invalid signature")
        raise AuthenticationError("invalid_signature", "The signature is not valid.")
    try:
        event = RazorpayEvent.model_validate_json(bytes(body))
        payment = None
        if event.event in CAPTURED_EVENTS:
            payment = RazorpayCapturedEvent.model_validate_json(bytes(body)).to_domain()
    except ValidationError as exc:
        # Pydantic's message would include customer details, so log only the field names.
        fields = [".".join(map(str, problem["loc"])) for problem in exc.errors()]
        logger.error("Razorpay webhook has unexpected content in: %s", ", ".join(fields))
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a known event.") from None
    return VerifiedEvent(event_id, event.event, payment)


@router.post("/webhooks/razorpay", responses={**BAD_INPUT, **BAD_SIGNATURE, **UNAVAILABLE})
def receive_razorpay_event(
    # Declared before the database session, so refused requests never use a connection.
    event: Annotated[VerifiedEvent, Depends(verified_event)],
    db: DbSession,
    cache: Cache,
) -> WebhookResponse:
    """Record and process a provider event. Any other answer than 200 makes Razorpay try again."""
    payment_service.handle_event(
        db, cache, provider_event_id=event.id, event_type=event.type, payment=event.payment
    )
    return WebhookResponse()
