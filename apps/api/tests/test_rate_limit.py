from app.core.security.rate_limit import FailedAttemptLimiter


def test_limiter_blocks_after_max_failures_and_recovers() -> None:
    now = [1000.0]
    limiter = FailedAttemptLimiter(3, 60, clock=lambda: now[0])
    for _ in range(3):
        assert limiter.retry_after("k") is None
        limiter.record_failure("k")
    retry = limiter.retry_after("k")
    assert retry is not None and 0 < retry <= 61
    assert limiter.retry_after("other") is None

    now[0] += 61
    assert limiter.retry_after("k") is None


def test_limiter_reset() -> None:
    limiter = FailedAttemptLimiter(1, 60)
    limiter.record_failure("k")
    assert limiter.retry_after("k") is not None
    limiter.reset("k")
    assert limiter.retry_after("k") is None
