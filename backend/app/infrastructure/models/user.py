from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, String, func, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.users import Actor, Role
from app.infrastructure.database import Base
from app.infrastructure.models.columns import enum_column


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("uuidv7()"))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(
        enum_column(Role, "role"),
        server_default=Role.CUSTOMER.value,
    )
    is_active: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def actor(self) -> Actor:
        return Actor(id=self.id, role=self.role)
