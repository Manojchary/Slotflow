"""Database tables. Import every model here so that migrations can see it."""

from app.infrastructure.models.user import User

__all__ = ["User"]
