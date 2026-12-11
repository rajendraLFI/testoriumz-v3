"""GET /health: open without a session. Names the checks, never their error details."""

import asyncio
from collections.abc import Awaitable, Callable

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from testoriumz.config import Settings
from testoriumz.storage.s3 import ObjectStore

log = structlog.get_logger(__name__)

HealthCheck = Callable[[], Awaitable[None]]
CHECK_TIMEOUT_SECONDS = 2.0

router = APIRouter(tags=["health"])


def default_health_checks(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> dict[str, HealthCheck]:
    async def database() -> None:
        async with sessionmaker() as session:
            await session.execute(text("SELECT 1"))

    async def redis() -> None:
        client = Redis.from_url(settings.redis_url)
        try:
            await client.ping()
        finally:
            await client.aclose()

    async def storage() -> None:
        await asyncio.to_thread(ObjectStore.from_settings(settings).check)

    return {"database": database, "redis": redis, "storage": storage}


async def _run(name: str, check: HealthCheck) -> str:
    try:
        await asyncio.wait_for(check(), CHECK_TIMEOUT_SECONDS)
    except Exception:
        log.warning("health_check_failed", check=name, exc_info=True)
        return "error"
    return "ok"


@router.get("/health")
async def health(request: Request) -> JSONResponse:
    checks: dict[str, HealthCheck] = request.app.state.health_checks
    names = list(checks)
    results = await asyncio.gather(*(_run(name, checks[name]) for name in names))
    outcome = dict(zip(names, results, strict=True))
    healthy = all(result == "ok" for result in results)
    return JSONResponse(
        {"status": "ok" if healthy else "degraded", "checks": outcome},
        status_code=200 if healthy else 503,
    )
