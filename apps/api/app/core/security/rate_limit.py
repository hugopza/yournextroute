"""In-memory sliding-window attempt limiter with atomic reservations.

A caller *reserves* an attempt before doing the expensive or sensitive work
(Argon2 verification, account creation). The check and the increment happen
under one lock, so a concurrent burst cannot exceed the limit: at most
``max_attempts`` reservations exist per key and window. Afterwards the caller
either keeps the reservation (a failure that counts) or releases it (success).

Memory is bounded: expired entries are purged periodically, and when more than
``max_keys`` keys are tracked the least recently used ones are evicted.

Per process only (fine for the single local instance); a multi-replica
deployment needs a shared store (Postgres table) instead.
"""

import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass


class RateLimitedError(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


@dataclass(frozen=True)
class Reservation:
    limiter: "AttemptLimiter"
    key: str
    stamp: float

    def release(self) -> None:
        self.limiter.release(self)


class AttemptLimiter:
    def __init__(
        self,
        max_attempts: int,
        window_seconds: float,
        *,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._clock = clock
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()
        self._purge_every = min(window_seconds, 60.0)
        self._last_purge = clock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._buckets)

    def _expire(self, bucket: deque[float], now: float) -> None:
        while bucket and now - bucket[0] >= self.window_seconds:
            bucket.popleft()

    def _purge(self, now: float) -> None:
        for key in list(self._buckets):
            bucket = self._buckets[key]
            self._expire(bucket, now)
            if not bucket:
                del self._buckets[key]
        self._last_purge = now

    def reserve(self, key: str) -> Reservation:
        """Count one attempt now, or raise :class:`RateLimitedError`."""
        with self._lock:
            now = self._clock()
            if now - self._last_purge >= self._purge_every:
                self._purge(now)
            bucket = self._buckets.get(key)
            if bucket is not None:
                self._expire(bucket, now)
                if len(bucket) >= self.max_attempts:
                    wait = self.window_seconds - (now - bucket[0])
                    raise RateLimitedError(max(1, int(wait) + 1))
                self._buckets.move_to_end(key)
            else:
                bucket = self._buckets[key] = deque()
                while len(self._buckets) > self.max_keys:
                    self._buckets.popitem(last=False)
            # Strictly increasing stamps so a release removes exactly its own.
            stamp = max(now, bucket[-1] + 1e-9) if bucket else now
            bucket.append(stamp)
            return Reservation(self, key, stamp)

    def release(self, reservation: Reservation) -> None:
        """Undo a reservation (the attempt succeeded and should not count)."""
        with self._lock:
            bucket = self._buckets.get(reservation.key)
            if bucket is None:
                return
            try:
                bucket.remove(reservation.stamp)
            except ValueError:
                pass
            if not bucket:
                del self._buckets[reservation.key]

    def reset(self, key: str) -> None:
        with self._lock:
            self._buckets.pop(key, None)


def reserve_all(pairs: Iterable[tuple[AttemptLimiter, str]]) -> list[Reservation]:
    """Reserve on every limiter or on none (releases partial reservations)."""
    reservations: list[Reservation] = []
    try:
        for limiter, key in pairs:
            reservations.append(limiter.reserve(key))
    except RateLimitedError:
        release_all(reservations)
        raise
    return reservations


def release_all(reservations: Iterable[Reservation]) -> None:
    for reservation in reservations:
        reservation.release()
