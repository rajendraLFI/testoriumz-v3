"""The failed-login limit (decision 0004, A3). Runs against the in-memory limiter (normal
suite) and Redis (marker `live`)."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest

from testoriumz.config import Settings
from testoriumz.platform.login_limit import (
    LoginLimiter,
    MemoryLoginLimiter,
    RedisLoginLimiter,
    limit_key,
)


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture(params=["memory", pytest.param("redis", marks=pytest.mark.live)])
async def limiter(request: pytest.FixtureRequest) -> AsyncIterator[LoginLimiter]:
    if request.param == "memory":
        yield MemoryLoginLimiter(max_failures=3, window_seconds=60)
        return
    settings: Settings = request.getfixturevalue("live_settings")
    # A key prefix per test run, so runs never see each other's counters.
    redis = RedisLoginLimiter(
        settings.redis_url, max_failures=3, window_seconds=1, prefix=f"test:{uuid.uuid4()}:"
    )
    yield redis
    await redis.close()


async def test_blocked_after_the_maximum_failures_and_cleared_by_success(
    limiter: LoginLimiter,
) -> None:
    key = limit_key("ann@example.com", "10.0.0.1")
    for _ in range(3):
        assert not await limiter.is_blocked(key)
        await limiter.record_failure(key)
    assert await limiter.is_blocked(key)
    # other emails and other addresses have their own counters
    assert not await limiter.is_blocked(limit_key("bob@example.com", "10.0.0.1"))
    assert not await limiter.is_blocked(limit_key("ann@example.com", "10.0.0.2"))
    await limiter.clear(key)
    assert not await limiter.is_blocked(key)


async def test_memory_counter_ends_with_its_window() -> None:
    clock = _Clock()
    limiter = MemoryLoginLimiter(max_failures=2, window_seconds=60, clock=clock)
    key = limit_key("ann@example.com", "10.0.0.1")
    await limiter.record_failure(key)
    await limiter.record_failure(key)
    assert await limiter.is_blocked(key)
    clock.now += 61
    assert not await limiter.is_blocked(key)


@pytest.mark.live
async def test_redis_counter_ends_with_its_window(live_settings: Settings) -> None:
    limiter = RedisLoginLimiter(
        live_settings.redis_url, max_failures=1, window_seconds=1, prefix=f"test:{uuid.uuid4()}:"
    )
    key = limit_key("ann@example.com", "10.0.0.1")
    await limiter.record_failure(key)
    assert await limiter.is_blocked(key)
    await asyncio.sleep(1.2)
    assert not await limiter.is_blocked(key)
    await limiter.close()


def test_key_hides_the_email_and_ignores_case_and_spaces() -> None:
    key = limit_key(" Ann@Example.com ", "10.0.0.1")
    assert key == limit_key("ann@example.com", "10.0.0.1")
    assert "ann" not in key and len(key) == 64
