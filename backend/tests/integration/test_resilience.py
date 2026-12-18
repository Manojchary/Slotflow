"""A slow or missing database, old records, and following one request through the logs."""

import json
import ssl
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from celery.contrib.testing.worker import start_worker
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import worker
from app.api.deps import ACCESS_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.core.security import create_access_token
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.celery_app import CLEAN_UP, ExpiryQueue, build_celery
from app.infrastructure.database import build_engine, build_session_factory
from app.infrastructure.models import IdempotencyRecord
from app.infrastructure.redis import RedisGuard
from app.main import create_app
from app.repositories import slot_repository
from app.services import cleanup_service
from app.tasks import expiry
from app.tasks.cleanup import clean_up
from tests.integration.booking_helpers import add_slots, add_user
from tests.settings import UNREACHABLE_DATABASE

pytestmark = pytest.mark.integration


def test_waiting_for_a_lock_ends_with_a_503_and_the_key_can_be_used_again(
    settings: Settings, db: Session
) -> None:
    (slot,) = add_slots(db)
    token = create_access_token(add_user(db, "asha").id, settings)
    app = create_app(settings.model_copy(update={"db_lock_timeout_ms": 200}))
    with TestClient(app, headers={CSRF_HEADER: "1"}, cookies={ACCESS_COOKIE: token}) as client:

        def hold() -> Any:
            return client.post(
                "/api/v1/bookings/holds",
                json={"slot_id": str(slot.id)},
                headers={"Idempotency-Key": "k"},
            )

        slot_repository.lock(db, slot.id)
        refused = hold()
        assert refused.status_code == 503
        assert refused.json()["error"]["code"] == "temporarily_unavailable"
        db.rollback()
        assert hold().status_code == 201


def test_a_stuck_query_is_stopped(settings: Settings) -> None:
    engine = build_engine(settings.model_copy(update={"db_statement_timeout_ms": 100}))
    with engine.connect() as connection, pytest.raises(OperationalError):
        connection.execute(text("SELECT pg_sleep(5)"))
    engine.dispose()


def test_a_database_outage_is_a_safe_503(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"database_url": SecretStr(UNREACHABLE_DATABASE)}))
    response = TestClient(app).get("/api/v1/venues")
    assert response.status_code == 503
    assert "127.0.0.1" not in response.text


def test_only_old_idempotency_records_are_deleted(
    db: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cleanup_service, "BATCH", 2)
    sessions = build_session_factory(db.get_bind())  # type: ignore[arg-type]
    cache = AvailabilityCache(settings, RedisGuard())
    monkeypatch.setattr(expiry, "connections", lambda: (sessions, cache))
    actor = add_user(db, "asha")
    now = datetime.now(UTC)
    ages = {"new": timedelta(0), "recent": timedelta(days=6, hours=23)}
    ages |= {f"old{number}": timedelta(days=7, minutes=1) for number in range(5)}
    db.add_all(
        IdempotencyRecord(
            actor_id=actor.id, scope="s", key=key, request_hash="h", created_at=now - age
        )
        for key, age in ages.items()
    )
    db.commit()

    clean_up()
    assert set(db.scalars(select(IdempotencyRecord.key))) == {"new", "recent"}


@pytest.mark.parametrize("url", ["redis://cache:6379/0", "rediss://cache:6379/0"])
def test_encrypted_redis_must_prove_who_it_is(settings: Settings, url: str) -> None:
    celery = build_celery(settings.model_copy(update={"redis_url": SecretStr(url)}))
    expected = {"ssl_cert_reqs": ssl.CERT_REQUIRED} if url.startswith("rediss") else None
    assert celery.conf.broker_use_ssl == expected


def test_the_scheduler_knows_every_regular_task(settings: Settings) -> None:
    scheduled = {entry["task"] for entry in build_celery(settings).conf.beat_schedule.values()}
    assert CLEAN_UP in scheduled
    assert scheduled <= set(worker.celery.tasks)


def test_the_worker_logs_the_request_that_queued_the_task(
    redis_settings: Settings,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The signal handlers in `app.worker` are active because the module is imported above."""
    monkeypatch.setattr("app.domain.bookings.HOLD_DURATION", timedelta(seconds=1))
    sessions = build_session_factory(db.get_bind())  # type: ignore[arg-type]
    cache = AvailabilityCache(redis_settings, RedisGuard())
    monkeypatch.setattr(expiry, "connections", lambda: (sessions, cache))
    (slot,) = add_slots(db)
    token = create_access_token(add_user(db, "asha").id, redis_settings)
    celery = build_celery(redis_settings)
    celery.set_current()

    with TestClient(
        create_app(redis_settings), headers={CSRF_HEADER: "1"}, cookies={ACCESS_COOKIE: token}
    ) as client:
        response = client.post(
            "/api/v1/bookings/holds",
            json={"slot_id": str(slot.id)},
            headers={"Idempotency-Key": "k"},
        )
    request_id = response.headers["X-Request-ID"]
    output = ""
    with start_worker(celery, perform_ping_check=False, pool="solo", loglevel="INFO"):
        deadline = time.monotonic() + 15
        while " expired" not in output and time.monotonic() < deadline:
            time.sleep(0.2)
            output += capsys.readouterr().err
    (line,) = [json.loads(line) for line in output.splitlines() if " expired" in line]
    assert line["request_id"] == request_id
    assert line["task"] == "slotflow.expire_hold"


def test_queueing_without_a_request_still_works(redis_settings: Settings, db: Session) -> None:
    actor = add_user(db, "asha")
    ExpiryQueue(redis_settings, RedisGuard()).expire_at(actor.id, datetime.now(UTC))
