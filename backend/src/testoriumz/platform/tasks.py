"""Platform background tasks. Beat runs the clean-up once a day: expired sessions
(decision 0004, A4) and idempotency keys older than 24 hours (Task 1.6)."""

from __future__ import annotations

import asyncio
import datetime as dt

from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.jobs.celery_app import CLEANUP_TASK_NAME, app, settings
from testoriumz.platform.idempotency import KEEP_FOR
from testoriumz.platform.sql import SqlPlatformStore
from testoriumz.platform.store import PlatformStore

__all__ = ["CLEANUP_TASK_NAME", "cleanup_platform", "cleanup_task"]


async def cleanup_platform(store: PlatformStore, *, now: dt.datetime) -> dict[str, int]:
    """Returns how many rows went, by kind."""
    return {
        "sessions": await store.delete_expired_sessions(now),
        "idempotency_keys": await store.delete_idempotency_keys_before(now - KEEP_FOR),
    }


@app.task(name=CLEANUP_TASK_NAME)
def cleanup_task() -> dict[str, int]:
    async def run() -> dict[str, int]:
        engine = make_engine(settings, null_pool=True)
        try:
            store = SqlPlatformStore(make_sessionmaker(engine))
            return await cleanup_platform(store, now=dt.datetime.now(dt.UTC))
        finally:
            await engine.dispose()

    return asyncio.run(run())
