from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database import Base
from app.infrastructure.models.columns import enum_column


class IdempotencyStatus(StrEnum):
    # Visible only inside the transaction that does the work, never after a commit.
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    REFUSED = "refused"


class IdempotencyRecord(Base):
    """The outcome of one logical request, so that a retry gets the same answer."""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("actor_id", "scope", "key", name="uq_idempotency_actor_scope_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("uuidv7()"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    scope: Mapped[str] = mapped_column(String(50))
    key: Mapped[str] = mapped_column(String(255))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[IdempotencyStatus] = mapped_column(
        enum_column(IdempotencyStatus, "status"), server_default=IdempotencyStatus.PENDING.value
    )
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
