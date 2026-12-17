"""User queries. The calling service owns the transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.models import User


def get_by_id(db: Session, user_id: UUID) -> User | None:
    return db.get(User, user_id)


def get_by_email(db: Session, normalized_email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalized_email))


def add(db: Session, user: User) -> None:
    """Insert now, so that a duplicate email fails here and not at commit."""
    db.add(user)
    db.flush()
