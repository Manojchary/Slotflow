"""Column types shared by several tables."""

from enum import StrEnum

from sqlalchemy import Enum


def enum_column(values: type[StrEnum], name: str) -> Enum:
    """Store an enum as text with a check constraint, which is easier to change than a type."""
    return Enum(
        values,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [member.value for member in members],
    )
