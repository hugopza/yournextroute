"""Minimal in-memory limiter for failed login attempts.

Per process only (fine for the single local instance); a multi-replica
deployment needs a shared store (Postgres table) instead.
"""

import threading
import time
from collections import deque
from collections.abc import Callable


class FailedAttemptLimiter:
    def __init__(
        self,
        max_failures: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._failures.setdefault(key, deque())
        while bucket and now - bucket[0] >= self.window_seconds:
            bucket.popleft()
        return bucket

    def retry_after(self, key: str) -> int | None:
        """Seconds until another attempt is allowed, or None if allowed now."""
        with self._lock:
            now = self._clock()
            bucket = self._prune(key, now)
            if len(bucket) < self.max_failures:
                if not bucket:
                    self._failures.pop(key, None)
                return None
            return max(1, int(self.window_seconds - (now - bucket[0])) + 1)

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
