"""Counts attempts in fixed time windows.

The counters live in Redis, so that every API process shares them. While Redis is down, each
process counts for itself. That allows somewhat more attempts, but never unlimited ones.
"""

from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import cast

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import RedisSettings
from app.infrastructure.redis import RedisGuard

MAX_LOCAL_COUNTERS = 10_000


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    attempts: int
    seconds: int


class RateLimiter:
    def __init__(self, settings: RedisSettings, guard: RedisGuard) -> None:
        self._guard = guard
        self._redis = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=settings.redis_timeout_seconds,
            socket_timeout=settings.redis_timeout_seconds,
            retry=Retry(NoBackoff(), 0),
        )
        self._lock = Lock()
        self._local: dict[str, tuple[float, int]] = {}

    def count(self, limit: Limit, subject: str) -> int | None:
        """Count one attempt. Return the seconds to wait if there were too many, else None."""
        key = _key(limit, subject)
        result = self._guard.run("count attempts", lambda: self._count_in_redis(key, limit))
        attempts, seconds_left = result or self._count_here(key, limit)
        return max(1, seconds_left) if attempts > limit.attempts else None

    def reset(self, limit: Limit, subject: str) -> None:
        key = _key(limit, subject)
        self._guard.run("reset attempts", lambda: self._redis.delete(key))
        with self._lock:
            self._local.pop(key, None)

    def _count_in_redis(self, key: str, limit: Limit) -> tuple[int, int]:
        with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.set(key, 0, ex=limit.seconds, nx=True)
            pipeline.incr(key)
            pipeline.ttl(key)
            _, attempts, seconds_left = cast(tuple[object, int, int], pipeline.execute())
        return attempts, seconds_left

    def _count_here(self, key: str, limit: Limit) -> tuple[int, int]:
        now = monotonic()
        with self._lock:
            if len(self._local) >= MAX_LOCAL_COUNTERS:
                running = {name: entry for name, entry in self._local.items() if entry[0] > now}
                # Too many different callers at once. Starting over keeps the memory bounded.
                self._local = running if len(running) < MAX_LOCAL_COUNTERS else {}
            ends_at, attempts = self._local.get(key, (0.0, 0))
            if ends_at <= now:
                ends_at, attempts = now + limit.seconds, 0
            self._local[key] = (ends_at, attempts + 1)
        return attempts + 1, int(ends_at - now)

    def close(self) -> None:
        self._redis.close()


def _key(limit: Limit, subject: str) -> str:
    return f"ratelimit:v1:{limit.name}:{subject}"
