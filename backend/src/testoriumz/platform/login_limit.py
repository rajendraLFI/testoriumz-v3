"""The failed-login limit (decision 0004, A3): after `max_failures` failed logins for one
email from one address within `window_seconds`, login is refused until the window ends.
A successful login clears the counter.

The key is a SHA-256 of the email and the address, so Redis never holds an email.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from typing import Protocol

from redis.asyncio import Redis


def limit_key(email: str, address: str) -> str:
    return hashlib.sha256(f"{email.strip().lower()}|{address}".encode()).hexdigest()


class LoginLimiter(Protocol):
    async def is_blocked(self, key: str) -> bool: ...

    async def record_failure(self, key: str) -> None: ...

    async def clear(self, key: str) -> None: ...


class MemoryLoginLimiter:
    """For tests. `clock` returns seconds."""

    def __init__(
        self,
        *,
        max_failures: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max = max_failures
        self._window = window_seconds
        self._clock = clock
        # key -> (failures, when the window ends)
        self._counts: dict[str, tuple[int, float]] = {}

    def _current(self, key: str) -> int:
        count, ends = self._counts.get(key, (0, 0.0))
        if self._clock() >= ends:
            self._counts.pop(key, None)
            return 0
        return count

    async def is_blocked(self, key: str) -> bool:
        return self._current(key) >= self._max

    async def record_failure(self, key: str) -> None:
        count = self._current(key)
        ends = self._counts[key][1] if count else self._clock() + self._window
        self._counts[key] = (count + 1, ends)

    async def clear(self, key: str) -> None:
        self._counts.pop(key, None)


class RedisLoginLimiter:
    """The counter lives in Redis, so every API process shares it. The window starts at
    the first failure."""

    def __init__(
        self,
        redis_url: str,
        *,
        max_failures: int,
        window_seconds: int,
        prefix: str = "tz:login-failures:",
    ) -> None:
        self._redis = Redis.from_url(redis_url)
        self._max = max_failures
        self._window = window_seconds
        self._prefix = prefix

    async def is_blocked(self, key: str) -> bool:
        count = await self._redis.get(self._prefix + key)
        return count is not None and int(count) >= self._max

    async def record_failure(self, key: str) -> None:
        # The key is created with its expiry before it is counted, in one transaction, so
        # a counter can never be left without an end (which would block a user for good).
        name = self._prefix + key
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.set(name, 0, ex=self._window, nx=True)
            pipe.incr(name)
            await pipe.execute()

    async def clear(self, key: str) -> None:
        await self._redis.delete(self._prefix + key)

    async def close(self) -> None:
        await self._redis.aclose()
