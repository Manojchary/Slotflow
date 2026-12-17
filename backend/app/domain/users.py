"""User roles and identity rules."""

import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    CUSTOMER = "customer"
    OWNER = "owner"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True)
class Actor:
    """The authenticated user an operation runs for."""

    id: UUID
    role: Role


def normalize_email(email: str) -> str:
    """Give every spelling of an address one stored form, so uniqueness ignores case."""
    return unicodedata.normalize("NFKC", email.strip()).lower()
