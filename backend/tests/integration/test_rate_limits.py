"""Limits on guessing passwords, creating accounts and blocking slots."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import rate_limits
from app.api.deps import ACCESS_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.core.security import create_access_token
from app.infrastructure import rate_limiter
from app.infrastructure.models import Booking, IdempotencyRecord
from app.infrastructure.rate_limiter import Limit, RateLimiter
from app.infrastructure.redis import RedisGuard
from app.main import create_app
from tests.integration.booking_helpers import add_slots, add_user
from tests.integration.test_auth import PASSWORD, login, register

pytestmark = pytest.mark.integration


@pytest.fixture(params=["redis", "no redis"])
def limited_client(
    request: pytest.FixtureRequest, settings: Settings, redis_settings: Settings
) -> Iterator[TestClient]:
    """The limits must hold with and without Redis."""
    chosen = redis_settings if request.param == "redis" else settings
    with TestClient(create_app(chosen), headers={CSRF_HEADER: "1"}) as client:
        yield client


def test_password_guessing_is_stopped_for_one_account_only(limited_client: TestClient) -> None:
    register(limited_client)
    register(limited_client, email="ravi@example.com")
    allowed = rate_limits.LOGIN_FOR_ACCOUNT.attempts
    answers = [login(limited_client, password="wrong") for _ in range(allowed)]
    assert {answer.status_code for answer in answers} == {401}

    # Now even the right password has to wait, or the limit would reveal it.
    for email in ("asha@example.com", " ASHA@example.com"):
        blocked = login(limited_client, email=email)
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "too_many_requests"
        assert 0 < int(blocked.headers["Retry-After"]) <= rate_limits.LOGIN_FOR_ACCOUNT.seconds
    assert login(limited_client, email="ravi@example.com").status_code == 200


def test_a_successful_login_clears_the_count(limited_client: TestClient) -> None:
    register(limited_client)
    for _ in range(3):
        for _ in range(rate_limits.LOGIN_FOR_ACCOUNT.attempts - 1):
            assert login(limited_client, password="wrong").status_code == 401
        assert login(limited_client).status_code == 200


def test_trying_many_accounts_is_stopped(
    limited_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rate_limits, "LOGIN_FROM_ADDRESS", Limit("test", 3, 60))
    answers = [login(limited_client, email=f"person{n}@example.com") for n in range(4)]
    assert [answer.status_code for answer in answers] == [401, 401, 401, 429]


@pytest.mark.parametrize(
    ("header", "answers"),
    [
        pytest.param("CloudFront-Viewer-Address", [201, 201, 201, 429], id="trusted"),
        pytest.param(None, [201, 429, 429, 429], id="ignored unless configured"),
    ],
)
def test_customers_behind_a_proxy_are_told_apart(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, header: str | None, answers: list[int]
) -> None:
    monkeypatch.setattr(rate_limits, "REGISTER_FROM_ADDRESS", Limit("test", 1, 60))
    app = create_app(settings.model_copy(update={"client_address_header": header}))
    # The last two customers share one IPv6 network.
    addresses = ["198.51.100.7:50123", "198.51.100.8:50123", "2001:db8::1:443", "2001:db8::2:80"]
    with TestClient(app, headers={CSRF_HEADER: "1"}) as client:
        received = [
            client.post(
                "/api/v1/auth/register",
                json={"email": f"person{number}@example.com", "password": PASSWORD},
                headers={"CloudFront-Viewer-Address": address},
            ).status_code
            for number, address in enumerate(addresses)
        ]
    assert received == answers


def test_mass_registration_is_stopped(
    limited_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rate_limits, "REGISTER_FROM_ADDRESS", Limit("test", 2, 60))
    answers = [register(limited_client, email=f"person{n}@example.com") for n in range(3)]
    assert [answer.status_code for answer in answers] == [201, 201, 429]


def test_one_customer_cannot_block_everything(
    limited_client: TestClient, db: Session, settings: Settings
) -> None:
    allowed = rate_limits.HOLD_BY_USER.attempts
    slots = add_slots(db, count=allowed + 1)

    def hold(name: str, index: int) -> int:
        limited_client.cookies.clear()
        limited_client.cookies.set(ACCESS_COOKIE, tokens[name])
        response = limited_client.post(
            "/api/v1/bookings/holds",
            json={"slot_id": str(slots[index].id)},
            headers={"Idempotency-Key": f"{name}-{index}"},
        )
        return int(response.status_code)

    tokens = {
        name: create_access_token(add_user(db, name).id, settings) for name in ("greedy", "asha")
    }
    assert {hold("greedy", index) for index in range(allowed)} == {201}
    assert hold("greedy", allowed) == 429
    # A refusal by the limit decides nothing about the slot or the key.
    assert db.scalar(select(func.count()).select_from(Booking)) == allowed
    assert db.scalar(select(func.count()).select_from(IdempotencyRecord)) == allowed
    assert hold("asha", allowed) == 201


def test_redis_gets_no_emails_and_counters_expire(redis_settings: Settings) -> None:
    with TestClient(create_app(redis_settings), headers={CSRF_HEADER: "1"}) as client:
        login(client, email="asha@example.com")
    with Redis.from_url(redis_settings.redis_url.get_secret_value()) as redis:
        keys = redis.keys("*")
        assert len(keys) == 2
        assert not any(b"asha" in key for key in keys)
        assert all(0 < redis.ttl(key) <= 300 for key in keys)


def test_local_counters_expire_and_stay_bounded(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = 1000.0
    monkeypatch.setattr(rate_limiter, "monotonic", lambda: clock)
    monkeypatch.setattr(rate_limiter, "MAX_LOCAL_COUNTERS", 5)
    limiter = RateLimiter(settings, RedisGuard())
    limit = Limit("test", 1, 60)
    assert limiter.count(limit, "asha") is None
    assert limiter.count(limit, "asha") == 60
    clock += 60
    assert limiter.count(limit, "asha") is None

    for _ in range(50):
        limiter.count(limit, str(uuid4()))
    assert len(limiter._local) <= 5
