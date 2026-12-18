"""Idempotency records. The calling service owns the transaction."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.infrastructure.models import IdempotencyRecord


def claim(
    db: Session, *, actor_id: UUID, scope: str, key: str, request_hash: str
) -> tuple[IdempotencyRecord, bool]:
    """Return the record for this key, and whether this transaction created it.

    When two requests use a new key at the same time, PostgreSQL makes the second one wait here
    until the first has finished. It then finds the first one's committed outcome. If the first
    one failed and rolled back, the second one gets the key.
    """
    created = db.scalar(
        insert(IdempotencyRecord)
        .values(actor_id=actor_id, scope=scope, key=key, request_hash=request_hash)
        .on_conflict_do_nothing(constraint="uq_idempotency_actor_scope_key")
        .returning(IdempotencyRecord)
    )
    if created is not None:
        return created, True
    winner = db.scalars(
        select(IdempotencyRecord).where(
            IdempotencyRecord.actor_id == actor_id,
            IdempotencyRecord.scope == scope,
            IdempotencyRecord.key == key,
        )
    ).one()
    return winner, False


def delete_older_than(db: Session, age: timedelta, *, limit: int) -> int:
    """Delete some old records and return how many."""
    old = (
        select(IdempotencyRecord.id)
        .where(IdempotencyRecord.created_at < func.now() - age)
        .order_by(IdempotencyRecord.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    deleted = db.scalars(
        delete(IdempotencyRecord)
        .where(IdempotencyRecord.id.in_(old))
        .returning(IdempotencyRecord.id)
        .execution_options(synchronize_session=False)
    )
    return len(deleted.all())
