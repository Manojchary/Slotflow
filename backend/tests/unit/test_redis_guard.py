import logging

import pytest
from kombu.exceptions import OperationalError
from redis import ConnectionError as RedisConnectionError

from app.infrastructure import redis
from app.infrastructure.redis import PAUSE_SECONDS, RedisGuard


@pytest.mark.parametrize("failure", [RedisConnectionError, OperationalError, OSError])
def test_an_outage_is_hidden_and_pauses_further_attempts(
    failure: type[Exception], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    clock = 1000.0
    monkeypatch.setattr(redis, "monotonic", lambda: clock)
    guard = RedisGuard()
    attempts = 0

    def broken() -> None:
        nonlocal attempts
        attempts += 1
        raise failure("redis://:s3cret@host")

    with caplog.at_level(logging.WARNING):
        assert guard.run("read", broken) is None
        assert guard.run("read", broken) is None
    assert attempts == 1
    assert "s3cret" not in caplog.text

    clock += PAUSE_SECONDS

    def recovered() -> str:
        # Only one caller tries again. The others do not wait for it.
        assert guard.run("read", broken) is None
        return "back"

    assert guard.run("read", recovered) == "back"
    assert attempts == 1
    assert guard.run("read", lambda: "normal") == "normal"


def test_bugs_are_not_hidden() -> None:
    def bug() -> None:
        raise ValueError

    with pytest.raises(ValueError):
        RedisGuard().run("read", bug)
