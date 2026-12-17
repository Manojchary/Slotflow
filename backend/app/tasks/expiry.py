"""Hold expiry tasks."""

from functools import lru_cache
from uuid import UUID

from celery import shared_task
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import WorkerSettings
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.celery_app import EXPIRE_HOLD, SWEEP_HOLDS
from app.infrastructure.database import build_engine, build_session_factory
from app.infrastructure.redis import RedisGuard
from app.services import expiry_service

# Lost connections, restarts, deadlocks and timeouts. Anything else is a bug, so it fails at once.
TRANSIENT = (OperationalError, InterfaceError, PoolTimeoutError)


@lru_cache
def connections() -> tuple[sessionmaker[Session], AvailabilityCache]:
    """Opened on first use, so that every worker process has its own."""
    settings = WorkerSettings()
    return (
        build_session_factory(build_engine(settings)),
        AvailabilityCache(settings, RedisGuard()),
    )


@shared_task(
    name=EXPIRE_HOLD,
    autoretry_for=TRANSIENT,
    max_retries=5,
    retry_backoff=2,
    retry_backoff_max=60,
    retry_jitter=True,
)
def expire_hold(booking_id: str) -> None:
    sessions, cache = connections()
    with sessions() as db:
        expiry_service.expire_hold(db, cache, UUID(booking_id))


@shared_task(name=SWEEP_HOLDS)
def sweep_overdue_holds() -> None:
    """Not retried, because the scheduler sends it again within a minute."""
    sessions, cache = connections()
    with sessions() as db:
        expiry_service.sweep_overdue_holds(db, cache)
