"""Create venues, resources, opening hours and slots.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column[UUID]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False)


def _created_at() -> sa.Column[datetime]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "venues",
        _id(),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("address", sa.String(300), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_venues")),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_venues_owner_id_users")),
        sa.CheckConstraint("status IN ('active', 'inactive')", name=op.f("ck_venues_status")),
    )
    op.create_index(op.f("ix_venues_owner_id"), "venues", ["owner_id"])

    op.create_table(
        "resources",
        _id(),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("price_paise", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("slots_created_through", sa.Date(), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resources")),
        sa.ForeignKeyConstraint(
            ["venue_id"], ["venues.id"], name=op.f("fk_resources_venue_id_venues")
        ),
        sa.CheckConstraint("status IN ('active', 'inactive')", name=op.f("ck_resources_status")),
        sa.CheckConstraint("duration_minutes > 0", name=op.f("ck_resources_duration_positive")),
        sa.CheckConstraint("capacity > 0", name=op.f("ck_resources_capacity_positive")),
        sa.CheckConstraint("price_paise > 0", name=op.f("ck_resources_price_positive")),
    )
    op.create_index(op.f("ix_resources_venue_id"), "resources", ["venue_id"])

    op.create_table(
        "opening_hours",
        _id(),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("opens_at", sa.Time(), nullable=False),
        sa.Column("closes_at", sa.Time(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_opening_hours")),
        sa.ForeignKeyConstraint(
            ["resource_id"], ["resources.id"], name=op.f("fk_opening_hours_resource_id_resources")
        ),
        sa.UniqueConstraint(
            "resource_id", "weekday", "opens_at", name=op.f("uq_opening_hours_resource_id")
        ),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name=op.f("ck_opening_hours_weekday_range")),
        sa.CheckConstraint(
            "closes_at > opens_at OR closes_at = '00:00'",
            name=op.f("ck_opening_hours_closes_after_opening"),
        ),
    )

    # Lets one exclusion constraint combine "same resource" with "overlapping time".
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "slots",
        _id(),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_slots")),
        sa.ForeignKeyConstraint(
            ["resource_id"], ["resources.id"], name=op.f("fk_slots_resource_id_resources")
        ),
        sa.UniqueConstraint("resource_id", "starts_at", "ends_at", name="uq_slots_resource_time"),
        sa.CheckConstraint("ends_at > starts_at", name=op.f("ck_slots_ends_after_start")),
        sa.CheckConstraint("status IN ('open', 'withdrawn')", name=op.f("ck_slots_status")),
    )
    op.execute(
        "ALTER TABLE slots ADD CONSTRAINT ex_slots_no_overlap EXCLUDE USING gist "
        "(resource_id WITH =, tstzrange(starts_at, ends_at) WITH &&) WHERE (status = 'open')"
    )


def downgrade() -> None:
    # Keeps btree_gist, because the database may have had it before this migration.
    op.drop_table("slots")
    op.drop_table("opening_hours")
    op.drop_table("resources")
    op.drop_table("venues")
