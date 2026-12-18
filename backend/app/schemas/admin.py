from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.payments import PaymentOutcome
from app.domain.users import Role
from app.domain.venues import Status


class _Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AdminUserResponse(_Output):
    id: UUID
    email: str
    role: Role
    is_active: bool
    created_at: datetime


class AdminVenueResponse(_Output):
    id: UUID
    name: str
    address: str
    timezone: str
    status: Status
    owner_email: str


class PaymentToReviewResponse(_Output):
    """`booking_id` is empty when the payment belongs to no known order."""

    id: UUID
    received_at: datetime
    outcome: PaymentOutcome
    provider_payment_id: str | None
    provider_order_id: str | None
    amount_paise: int | None = Field(description="As reported by the provider.")
    currency: str | None
    booking_id: UUID | None
    customer_email: str | None
