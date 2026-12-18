"""Regular cleanup."""

from celery import shared_task

from app.infrastructure.celery_app import CLEAN_UP
from app.services import cleanup_service
from app.tasks import expiry


@shared_task(name=CLEAN_UP)
def clean_up() -> None:
    """Not retried, because the scheduler sends it again within an hour."""
    sessions, _ = expiry.connections()
    with sessions() as db:
        cleanup_service.delete_old_idempotency_records(db)
