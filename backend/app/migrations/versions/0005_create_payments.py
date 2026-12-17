"""Create payment attempts and the ledger of provider events.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payment_attempts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("provider_order_id", sa.String(64), nullable=True),
        sa.Column("provider_payment_id", sa.String(64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_attempts")),
        sa.ForeignKeyConstraint(
            ["booking_id"], ["bookings.id"], name=op.f("fk_payment_attempts_booking_id_bookings")
        ),
        sa.UniqueConstraint(
            "provider_order_id", name=op.f("uq_payment_attempts_provider_order_id")
        ),
        sa.UniqueConstraint(
            "provider_payment_id", name=op.f("uq_payment_attempts_provider_payment_id")
        ),
        sa.CheckConstraint("amount_paise > 0", name=op.f("ck_payment_attempts_amount_positive")),
        sa.CheckConstraint(
            "status IN ('creating', 'open', 'failed', 'paid', 'needs_review')",
            name=op.f("ck_payment_attempts_status"),
        ),
    )
    op.create_index(op.f("ix_payment_attempts_booking_id"), "payment_attempts", ["booking_id"])
    op.create_index(
        "uq_live_payment_attempt_per_booking",
        "payment_attempts",
        ["booking_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'failed'"),
    )

    op.create_table(
        "payment_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("provider_event_id", sa.String(255), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("payment_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("provider_order_id", sa.String(64), nullable=True),
        sa.Column("provider_payment_id", sa.String(64), nullable=True),
        sa.Column("amount_paise", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(10), nullable=True),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(20), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_events")),
        sa.ForeignKeyConstraint(
            ["payment_attempt_id"],
            ["payment_attempts.id"],
            name=op.f("fk_payment_events_payment_attempt_id_payment_attempts"),
        ),
        sa.UniqueConstraint("provider_event_id", name=op.f("uq_payment_events_provider_event_id")),
        sa.CheckConstraint(
            "(outcome IS NULL) = (processed_at IS NULL)",
            name=op.f("ck_payment_events_processed_together"),
        ),
        sa.CheckConstraint(
            "outcome IN ('confirmed', 'already_recorded', 'ignored', 'late_payment', "
            "'amount_mismatch', 'booking_mismatch', 'extra_payment', 'unknown_order')",
            name=op.f("ck_payment_events_outcome"),
        ),
    )
    op.create_index(
        op.f("ix_payment_events_payment_attempt_id"), "payment_events", ["payment_attempt_id"]
    )


def downgrade() -> None:
    op.drop_table("payment_events")
    op.drop_table("payment_attempts")
