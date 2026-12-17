from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, StringConstraints

# PostgreSQL cannot store a NUL character, and no name needs control characters.
_PRINTABLE = r"^[^\x00-\x1f\x7f]+$"

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=_PRINTABLE)
]
Address = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=_PRINTABLE)
]


class Pagination(BaseModel):
    limit: int = Query(default=20, ge=1, le=100)
    offset: int = Query(default=0, ge=0, le=100_000)


class Page[Item](BaseModel):
    """One page of a list. `total` counts the items on all pages."""

    items: list[Item]
    total: int
