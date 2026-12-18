"""Celery configuration, shared by the API (which only sends tasks), worker and scheduler."""

from datetime import datetime, timedelta
from ssl import CERT_REQUIRED
from uuid import UUID

from celery import Celery

from app.core.config import RedisSettings
from app.core.logging import log_context
from app.infrastructure.redis import RedisGuard

EXPIRE_HOLD = "slotflow.expire_hold"
SWEEP_HOLDS = "slotflow.sweep_overdue_holds"
CLEAN_UP = "slotflow.clean_up"
SWEEP_INTERVAL = timedelta(seconds=60)
CLEAN_UP_INTERVAL = timedelta(hours=1)


def build_celery(settings: RedisSettings) -> Celery:
    url = settings.redis_url.get_secret_value()
    celery = Celery("slotflow", broker=url)
    celery.conf.update(
        # Without this, Celery encrypts but accepts any server.
        broker_use_ssl={"ssl_cert_reqs": CERT_REQUIRED} if url.startswith("rediss://") else None,
        task_default_queue="slotflow",
        # PostgreSQL holds every outcome, so there is nothing to keep in Redis.
        task_ignore_result=True,
        task_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        # Acknowledge after the work, so a task survives a crashed worker. Tasks are repeatable.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_cancel_long_running_tasks_on_connection_loss=True,
        task_time_limit=60,
        broker_connection_retry_on_startup=True,
        broker_connection_timeout=settings.redis_timeout_seconds,
        broker_transport_options={
            "socket_connect_timeout": settings.redis_timeout_seconds,
            # Must stay longer than a hold, because a waiting task counts as unacknowledged.
            "visibility_timeout": 3600,
        },
        beat_schedule={
            "sweep-overdue-holds": {
                "task": SWEEP_HOLDS,
                "schedule": SWEEP_INTERVAL,
                # While no worker runs, old sweeps disappear instead of piling up.
                "options": {"expires": SWEEP_INTERVAL.total_seconds()},
            },
            "clean-up": {
                "task": CLEAN_UP,
                "schedule": CLEAN_UP_INTERVAL,
                "options": {"expires": CLEAN_UP_INTERVAL.total_seconds()},
            },
        },
    )
    return celery


class ExpiryQueue:
    """Asks the worker to expire a hold on time. The sweep covers any request that is lost."""

    def __init__(self, settings: RedisSettings, guard: RedisGuard) -> None:
        self._celery = build_celery(settings)
        self._guard = guard

    def expire_at(self, booking_id: UUID, expires_at: datetime) -> None:
        """Call this only after the hold is committed."""
        # One second of margin, because the worker's clock may run ahead of the database's.
        moment = expires_at + timedelta(seconds=1)
        # The worker logs the same request id, so that one search finds both.
        headers = {"request_id": (log_context.get() or {}).get("request_id")}
        self._guard.run(
            "queue hold expiry",
            lambda: self._celery.send_task(
                EXPIRE_HOLD, args=[str(booking_id)], eta=moment, retry=False, headers=headers
            ),
        )

    def close(self) -> None:
        self._celery.close()
