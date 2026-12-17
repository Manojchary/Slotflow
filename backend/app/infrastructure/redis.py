"""Shared handling of Redis outages. Nothing in SlotFlow may fail because Redis is down."""

import logging
from collections.abc import Callable
from threading import Lock
from time import monotonic

from kombu.exceptions import KombuError
from redis import RedisError

logger = logging.getLogger(__name__)

PAUSE_SECONDS = 5.0


class RedisGuard:
    """Runs optional Redis work, and stops trying for a moment after a failure.

    Without the pause, every request during an outage would wait for its own timeout. After a
    pause, one request tries Redis again while the others still go without it.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._failing = False
        self._paused_until = 0.0

    def _may_try(self) -> bool:
        with self._lock:
            if not self._failing:
                return True
            if monotonic() < self._paused_until:
                return False
            self._paused_until = monotonic() + PAUSE_SECONDS
            return True

    def run[Result](self, purpose: str, action: Callable[[], Result]) -> Result | None:
        """Return the result, or None if Redis is unavailable."""
        if not self._may_try():
            return None
        try:
            result = action()
        except (RedisError, KombuError, OSError) as exc:
            with self._lock:
                self._failing = True
                self._paused_until = monotonic() + PAUSE_SECONDS
            # The message can include host names and credentials, so log only the type.
            logger.warning("Redis is unavailable (%s): %s", purpose, type(exc).__name__)
            return None
        self._failing = False
        return result
