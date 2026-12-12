"""The Celery app, its three queues, Beat, and the job runner every task goes through.

Workers: `celery -A testoriumz.jobs.celery_app worker -Q <documents|ai|execution>`.
"""

import asyncio
import datetime as dt
import functools
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from celery import Celery
from kombu import Exchange, Queue

from testoriumz.config import Settings
from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.errors import ConflictError
from testoriumz.jobs.models import SqlJobStore
from testoriumz.jobs.runs import JobHandle, JobStatus, JobStore, advance_job, is_stuck, utcnow
from testoriumz.logging_config import configure_logging

log = structlog.get_logger(__name__)

DOCUMENTS_QUEUE = "documents"
AI_QUEUE = "ai"
EXECUTION_QUEUE = "execution"
QUEUES = (DOCUMENTS_QUEUE, AI_QUEUE, EXECUTION_QUEUE)

DEMO_TASK_NAME = "jobs.demo"
SWEEP_TASK_NAME = "jobs.sweep_stuck"
CLEANUP_TASK_NAME = "platform.cleanup"
# Read an uploaded document version into blocks (Task 3a.3); routed by "documents.*".
PARSE_TASK_NAME = "documents.parse"
# Modules whose tasks every worker and Beat must know.
TASK_MODULES = ["testoriumz.platform.tasks", "testoriumz.jobs.parse_worker"]

# Exact names first; later stages add theirs (for example "execution.interpret" on "ai").
# Patterns route the rest by the task name's first part.
TASK_ROUTES: dict[str, dict[str, str]] = {
    DEMO_TASK_NAME: {"queue": AI_QUEUE},
    SWEEP_TASK_NAME: {"queue": AI_QUEUE},
    "documents.*": {"queue": DOCUMENTS_QUEUE},
    "ai.*": {"queue": AI_QUEUE},
    "execution.*": {"queue": EXECUTION_QUEUE},
}

MAX_ERROR_LENGTH = 2000

JobFunction = Callable[[JobHandle], Awaitable[None]]


def make_celery(settings: Settings) -> Celery:
    celery = Celery("testoriumz", broker=settings.redis_url, include=TASK_MODULES)
    celery.conf.update(
        # Each queue has its own direct exchange and routing key, so a task routed to one
        # queue is never delivered to another queue's workers.
        task_queues=[
            Queue(name, Exchange(name, type="direct"), routing_key=name) for name in QUEUES
        ],
        task_default_exchange=AI_QUEUE,
        task_default_routing_key=AI_QUEUE,
        task_default_queue=AI_QUEUE,
        task_routes=TASK_ROUTES,
        # Status lives in job_runs, not in a Celery result backend.
        task_ignore_result=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        worker_hijack_root_logger=False,
        broker_connection_retry_on_startup=True,
        timezone="UTC",
        beat_schedule={
            "sweep-stuck-jobs": {"task": SWEEP_TASK_NAME, "schedule": 60.0},
            "platform-cleanup": {"task": CLEANUP_TASK_NAME, "schedule": 24 * 3600.0},
        },
    )
    return celery


settings = Settings()
configure_logging(settings.log_level)
app = make_celery(settings)


def _error_text(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH]


async def _keep_heartbeat(
    store: JobStore, job_id: str, every: float, now: Callable[[], dt.datetime]
) -> None:
    while True:
        await asyncio.sleep(every)
        try:
            await store.heartbeat(job_id, now())
        except Exception:
            log.warning("job_heartbeat_failed", job_id=job_id, exc_info=True)


async def _record_failure(
    store: JobStore, job_id: str, error: str, now: Callable[[], dt.datetime]
) -> JobStatus | None:
    """Its own guarded step: a database error here is logged, never raised to the worker."""
    try:
        moved = await store.transition(job_id, "running", "failed", now=now(), error=error)
    except Exception:
        log.exception("job_failure_not_recorded", job_id=job_id)
        return None
    return "failed" if moved else None


async def run_job(
    store: JobStore,
    job_id: str,
    fn: JobFunction,
    *,
    heartbeat_every: float,
    now: Callable[[], dt.datetime] = utcnow,
) -> JobStatus | None:
    """Runs one job: queued -> running -> succeeded, or failed with the error text.

    Returns the final status, or None if it could not be recorded. Never raises because the
    job failed, so the worker keeps running.
    """
    log_ = log.bind(job_id=job_id)
    snap = await store.get(job_id)
    if snap is None:
        log_.warning("job_missing")
        return None
    try:
        advance_job(snap.status, "running")
    except ConflictError:
        log_.info("job_not_runnable", status=snap.status)
        return snap.status
    if not await store.transition(job_id, snap.status, "running", now=now()):
        log_.info("job_moved_by_someone_else")
        return None

    log_.info("job_started", kind=snap.kind)
    beat = asyncio.create_task(_keep_heartbeat(store, job_id, heartbeat_every, now))
    try:
        await fn(JobHandle(store, job_id, now))
    except Exception as exc:
        log_.warning("job_failed", error_type=type(exc).__name__, exc_info=True)
        return await _record_failure(store, job_id, _error_text(exc), now)
    finally:
        beat.cancel()
        await asyncio.gather(beat, return_exceptions=True)

    try:
        if await store.transition(job_id, "running", "succeeded", now=now()):
            log_.info("job_succeeded")
            return "succeeded"
        current = await store.get(job_id)  # cancelled or swept while it ran
        return current.status if current else None
    except Exception:
        log_.exception("job_success_not_recorded")
        return None


async def sweep_stuck(store: JobStore, *, now: dt.datetime, stale_after: dt.timedelta) -> list[str]:
    """Fails running jobs whose worker stopped sending heartbeats."""
    failed: list[str] = []
    for snap in await store.list_running():
        last_seen = snap.heartbeat_at or snap.started_at or snap.created_at
        if not is_stuck(snap.status, last_seen, now, stale_after):
            continue
        moved = await store.transition(
            snap.id, "running", "failed", now=now, error="heartbeat_lost"
        )
        if moved:
            log.warning("job_heartbeat_lost", job_id=snap.id, kind=snap.kind)
            failed.append(snap.id)
    return failed


async def demo_job(handle: JobHandle, *, steps: int, fail: bool, step_seconds: float = 0.5) -> None:
    """The V0 demo: reports progress step by step, and fails at the end if asked to."""
    for step in range(1, steps + 1):
        await asyncio.sleep(step_seconds)
        await handle.progress(step=step, total=steps)
    if fail:
        raise RuntimeError("Demo failure requested")


def _with_store[T](work: Callable[[JobStore], Awaitable[T]]) -> T:
    """Runs async work with a fresh engine: each Celery task gets its own event loop."""

    async def main() -> T:
        engine = make_engine(settings, null_pool=True)
        try:
            return await work(SqlJobStore(make_sessionmaker(engine)))
        finally:
            await engine.dispose()

    return asyncio.run(main())


@app.task(name=DEMO_TASK_NAME)
def demo_task(job_id: str, fail: bool = False, steps: int = 5) -> str | None:
    fn = functools.partial(demo_job, steps=steps, fail=fail)
    return _with_store(
        lambda store: run_job(
            store, job_id, fn, heartbeat_every=settings.job_heartbeat_interval_seconds
        )
    )


@app.task(name=SWEEP_TASK_NAME)
def sweep_task() -> list[str]:
    timeout = dt.timedelta(seconds=settings.job_heartbeat_timeout_seconds)
    return _with_store(lambda store: sweep_stuck(store, now=utcnow(), stale_after=timeout))


def celery_enqueue(task_name: str, kwargs: dict[str, Any]) -> None:
    """Sends a task by name; its queue comes from TASK_ROUTES."""
    app.send_task(task_name, kwargs=kwargs)
