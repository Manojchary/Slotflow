"""Create bookings and idempotency records, and let booked slots outlive a schedule change.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _replace_slot_rules(statuses: str, occupied: str) -> None:
    op.execute("ALTER TABLE slots DROP CONSTRAINT ex_slots_no_overlap")
    op.execute("ALTER TABLE slots DROP CONSTRAINT ck_slots_status")
    op.execute(f"ALTER TABLE slots ADD CONSTRAINT ck_slots_status CHECK (status IN ({statuses}))")
    op.execute(
        "ALTER TABLE slots ADD CONSTRAINT ex_slots_no_overlap EXCLUDE USING gist "
        "(resource_id WITH =, tstzrange(starts_at, ends_at) WITH &&) "
        f"WHERE (status IN ({occupied}))"
    )


def upgrade() -> None:
    _replace_slot_rules("'open', 'retained', 'withdrawn'", "'open', 'retained'")

    op.create_table(
        "bookings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bookings")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_bookings_user_id_users")),
        sa.ForeignKeyConstraint(["slot_id"], ["slots.id"], name=op.f("fk_bookings_slot_id_slots")),
        sa.CheckConstraint("amount_paise > 0", name=op.f("ck_bookings_amount_positive")),
        sa.CheckConstraint(
            "status IN ('held', 'confirmed', 'expired', 'cancelled')",
            name=op.f("ck_bookings_status"),
        ),
    )
    op.create_index(
        "uq_active_booking_per_slot",
        "bookings",
        ["slot_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('held', 'confirmed')"),
    )
    op.create_index(op.f("ix_bookings_slot_id"), "bookings", ["slot_id"])
    op.create_index("ix_bookings_user_history", "bookings", ["user_id", sa.text("created_at DESC")])
    op.create_index(
        "ix_bookings_hold_expiry",
        "bookings",
        ["expires_at"],
        postgresql_where=sa.text("status = 'held'"),
    )

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(50), nullable=False),
        sa.Column("key", sa.String(255), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("response_body", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotency_records")),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_idempotency_records_actor_id_users")
        ),
        sa.UniqueConstraint("actor_id", "scope", "key", name="uq_idempotency_actor_scope_key"),
        sa.CheckConstraint(
            "status IN ('pending', 'succeeded', 'refused')",
            name=op.f("ck_idempotency_records_status"),
        ),
    )


def downgrade() -> None:
    op.drop_table("idempotency_records")
    op.drop_table("bookings")
    op.execute("UPDATE slots SET status = 'withdrawn' WHERE status = 'retained'")
    _replace_slot_rules("'open', 'withdrawn'", "'open'")
