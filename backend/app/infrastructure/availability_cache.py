"""Short-lived copies of the free slots of one resource on one day.

This only speeds up reading. Creating a hold always checks PostgreSQL. If an entry cannot be
removed, or a slow reader stores an old answer, the short lifetime limits how long it is wrong.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import date
from typing import cast
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import RedisSettings
from app.domain.schedules import FreeSlot
from app.infrastructure.redis import RedisGuard

_slots = TypeAdapter(list[FreeSlot])


def _key(resource_id: UUID, day: date) -> str:
    """The day is in the venue's time zone. Raise the version when the stored format changes."""
    return f"availability:v1:{resource_id}:{day.isoformat()}"


class AvailabilityCache:
    def __init__(self, settings: RedisSettings, guard: RedisGuard) -> None:
        self._ttl = settings.availability_cache_seconds
        self._guard = guard
        self._redis = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=settings.redis_timeout_seconds,
            socket_timeout=settings.redis_timeout_seconds,
            # The caller can always do without Redis, so failing fast beats retrying.
            retry=Retry(NoBackoff(), 0),
        )

    def get(self, resource_id: UUID, days: Sequence[date]) -> dict[date, list[FreeSlot]]:
        """Return the days that are cached. An empty list means a day without free slots."""
        if self._ttl == 0:
            return {}
        keys = [_key(resource_id, day) for day in days]
        values = self._guard.run(
            "read availability", lambda: cast(list[bytes | None], self._redis.mget(keys))
        )
        found = {}
        for day, value in zip(days, values or [], strict=False):
            if value is not None:
                try:
                    found[day] = _slots.validate_json(value)
                except ValidationError:
                    continue
        return found

    def put(self, resource_id: UUID, slots_by_day: Mapping[date, list[FreeSlot]]) -> None:
        if self._ttl == 0:
            return

        def store() -> None:
            with self._redis.pipeline(transaction=False) as pipeline:
                for day, slots in slots_by_day.items():
                    pipeline.set(_key(resource_id, day), _slots.dump_json(slots), ex=self._ttl)
                pipeline.execute()

        self._guard.run("store availability", store)

    def forget(self, resource_id: UUID, days: Collection[date]) -> None:
        """Call this only after the change is committed, or a reader could store the old state."""
        keys = [_key(resource_id, day) for day in days]
        if keys:
            self._guard.run("invalidate availability", lambda: self._redis.delete(*keys))

    def close(self) -> None:
        self._redis.close()
