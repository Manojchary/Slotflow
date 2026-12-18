"""Removing records that nobody needs any more."""

import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from app.repositories import idempotency_repository

logger = logging.getLogger(__name__)

# Browsers retry within seconds or minutes, so a week leaves a wide margin.
IDEMPOTENCY_RETENTION = timedelta(days=7)
BATCH = 1000


def delete_old_idempotency_records(db: Session) -> int:
    """Delete in small transactions, so that nobody waits long for a lock."""
    total = 0
    while deleted := idempotency_repository.delete_older_than(
        db, IDEMPOTENCY_RETENTION, limit=BATCH
    ):
        db.commit()
        total += deleted
    if total:
        logger.info("Deleted %s old idempotency records", total)
    return total
