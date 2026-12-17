from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.domain.payments import CapturedPayment, PaymentStatus


class CheckoutResponse(BaseModel):
    """Options for Razorpay Checkout. Opening or finishing Checkout does not prove a payment."""

    model_config = ConfigDict(from_attributes=True)

    key_id: str = Field(description="The public key id.")
    order_id: str
    amount_paise: int
    currency: str
    expires_at: datetime = Field(description="When the hold ends. A later payment is not booked.")


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: PaymentStatus = Field(
        description="`paid` means the booking was confirmed. `needs_review` means that money "
        "arrived but the booking was not confirmed, for example because the hold had ended."
    )
    amount_paise: int


class WebhookResponse(BaseModel):
    status: Literal["ok"] = "ok"


# The parts of Razorpay's messages that matter here. Everything else is ignored and not stored.


class _Payment(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    order_id: str | None = Field(max_length=64)
    amount: StrictInt
    currency: str = Field(max_length=10)
    status: Literal["captured"]


class _Order(BaseModel):
    receipt: str | None = None


class _PaymentEntity(BaseModel):
    entity: _Payment


class _OrderEntity(BaseModel):
    entity: _Order


class _CapturedPayload(BaseModel):
    payment: _PaymentEntity
    order: _OrderEntity | None = None


class RazorpayEvent(BaseModel):
    event: str = Field(min_length=1, max_length=100)


class RazorpayCapturedEvent(RazorpayEvent):
    payload: _CapturedPayload

    def to_domain(self) -> CapturedPayment:
        payment, order = self.payload.payment.entity, self.payload.order
        return CapturedPayment(
            payment_id=payment.id,
            order_id=payment.order_id,
            amount_paise=payment.amount,
            currency=payment.currency,
            receipt=order.entity.receipt if order else None,
        )
