"""Registration, login and role changes."""

import logging
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.domain.errors import AuthenticationError, ConflictError, NotFoundError
from app.domain.users import Role, normalize_email
from app.infrastructure.database import violated_constraint
from app.infrastructure.models import User
from app.repositories import user_repository

logger = logging.getLogger(__name__)


def register_customer(db: Session, *, email: str, password: str) -> User:
    """Public registration always creates a customer."""
    user = User(
        email=normalize_email(email),
        password_hash=security.hash_password(password),
        role=Role.CUSTOMER,
    )
    try:
        user_repository.add(db, user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if violated_constraint(exc) == "uq_users_email":
            raise ConflictError(
                "email_taken", "An account with this email already exists."
            ) from None
        raise
    return user


def authenticate(db: Session, *, email: str, password: str) -> User:
    """Give the same answer for an unknown email, a wrong password and a disabled account."""
    user = user_repository.get_by_email(db, normalize_email(email))
    password_matches = security.verify_password(password, user.password_hash if user else None)
    if user is None or not password_matches or not user.is_active:
        raise AuthenticationError("invalid_credentials", "Email or password is incorrect.")
    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)
        db.commit()
    return user


def get_active_user(db: Session, user_id: UUID) -> User:
    user = user_repository.get_by_id(db, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("not_authenticated", "Please log in.")
    return user


def set_role(db: Session, *, email: str, role: Role) -> User:
    user = user_repository.get_by_email(db, normalize_email(email))
    if user is None:
        raise NotFoundError("user_not_found", "No account uses this email.")
    previous = user.role
    user.role = role
    db.commit()
    logger.info("Role of user %s changed from %s to %s", user.id, previous.value, role.value)
    return user
