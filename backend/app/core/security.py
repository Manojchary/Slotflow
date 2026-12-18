"""Password hashing and access tokens."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr

from app.core.config import Settings

ALGORITHM = "HS256"
ISSUER = "slotflow"
AUDIENCE = "slotflow-api"
ACCESS_TOKEN_TYPE = "access"  # noqa: S105 - a label, not a secret

# Argon2id with the OWASP baseline: 19 MiB of memory, two passes, one lane.
_hasher = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
_UNKNOWN_USER_HASH = _hasher.hash("no account uses this value")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Do the same work for an unknown user, so timing does not reveal who has an account."""
    try:
        matches = _hasher.verify(password_hash or _UNKNOWN_USER_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


class InvalidTokenError(Exception):
    """The token is missing a claim, expired, altered or of the wrong type."""


def create_access_token(user_id: UUID, settings: Settings) -> str:
    """The token names the user and nothing else. The role is read from the database."""
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "type": ACCESS_TOKEN_TYPE,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def read_access_token(token: str, settings: Settings) -> UUID:
    try:
        return _read_token(token, settings.jwt_secret)
    except InvalidTokenError:
        if settings.jwt_previous_secret is None:
            raise
        return _read_token(token, settings.jwt_previous_secret)


def _read_token(token: str, key: SecretStr) -> UUID:
    try:
        claims = jwt.decode(
            token,
            key.get_secret_value(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["sub", "type", "iss", "aud", "iat", "exp"]},
        )
        if claims["type"] != ACCESS_TOKEN_TYPE:
            raise InvalidTokenError
        return UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise InvalidTokenError from exc
