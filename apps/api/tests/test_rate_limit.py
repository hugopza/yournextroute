import threading

import pytest

from app.core.security.rate_limit import (
    AttemptLimiter,
    RateLimitedError,
    reserve_all,
)


def test_limiter_blocks_after_max_attempts_and_recovers() -> None:
    now = [1000.0]
    limiter = AttemptLimiter(3, 60, clock=lambda: now[0])
    for _ in range(3):
        limiter.reserve("k")
    with pytest.raises(RateLimitedError) as excinfo:
        limiter.reserve("k")
    assert 0 < excinfo.value.retry_after <= 61
    limiter.reserve("other")  # independent key

    now[0] += 61
    limiter.reserve("k")


def test_release_and_reset_undo_attempts() -> None:
    limiter = AttemptLimiter(1, 60)
    reservation = limiter.reserve("k")
    with pytest.raises(RateLimitedError):
        limiter.reserve("k")
    reservation.release()
    limiter.reserve("k")
    limiter.reset("k")
    limiter.reserve("k")


def test_reservation_is_atomic_under_concurrency() -> None:
    limiter = AttemptLimiter(3, 60)
    barrier = threading.Barrier(20)
    granted: list[bool] = []
    lock = threading.Lock()

    def attempt() -> None:
        barrier.wait()
        try:
            limiter.reserve("victim@example.test")
            ok = True
        except RateLimitedError:
            ok = False
        with lock:
            granted.append(ok)

    threads = [threading.Thread(target=attempt) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert granted.count(True) == 3


def test_memory_is_bounded_and_expired_keys_are_purged() -> None:
    now = [0.0]
    limiter = AttemptLimiter(5, 60, max_keys=100, clock=lambda: now[0])
    for i in range(1000):
        limiter.reserve(f"key-{i}")
    assert len(limiter) == 100  # least recently used keys evicted
    now[0] += 61
    limiter.reserve("fresh")  # triggers the periodic purge
    assert len(limiter) == 1


def test_reserve_all_is_all_or_nothing() -> None:
    a, b = AttemptLimiter(5, 60), AttemptLimiter(1, 60)
    b.reserve("ip")
    with pytest.raises(RateLimitedError):
        reserve_all([(a, "email"), (b, "ip")])
    # The partial reservation on ``a`` was released.
    for _ in range(5):
        a.reserve("email")
