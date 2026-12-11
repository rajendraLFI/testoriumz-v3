"""Every long task is a job run row; these are its allowed moves."""

import asyncio
import datetime as dt
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Protocol

from testoriumz.errors import ConflictError

JobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]

_ALLOWED: dict[str, frozenset[str]] = {
    "queued": frozenset({"running", "cancelled", "failed"}),
    "running": frozenset({"succeeded", "failed", "cancelled"}),
}


def advance_job(current: JobStatus, target: JobStatus) -> JobStatus:
    if target not in _ALLOWED.get(current, frozenset()):
        raise ConflictError("bad_transition", f"A job cannot go from {current} to {target}")
    return target


def is_stuck(
    status: JobStatus, heartbeat_at: dt.datetime, now: dt.datetime, timeout: dt.timedelta
) -> bool:
    """A running job with no heartbeat for too long is failed by the sweeper, never left running."""
    return status == "running" and now - heartbeat_at > timeout


TERMINAL: frozenset[str] = frozenset({"succeeded", "failed", "cancelled"})


@dataclass(frozen=True)
class JobSnapshot:
    id: str
    tenant_id: str
    project_id: str
    kind: str
    status: JobStatus
    progress: dict[str, Any]
    warnings: list[str]
    error: str | None
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None
    heartbeat_at: dt.datetime | None


class JobStore(Protocol):
    """Where job runs live: Postgres in the app (`SqlJobStore`), memory in tests."""

    async def create(
        self, *, tenant_id: str, project_id: str, kind: str, created_by: str, now: dt.datetime
    ) -> JobSnapshot: ...

    async def get(self, job_id: str) -> JobSnapshot | None: ...

    async def get_scoped(
        self, job_id: str, tenant_id: str, project_id: str
    ) -> JobSnapshot | None: ...

    async def transition(
        self,
        job_id: str,
        current: JobStatus,
        target: JobStatus,
        *,
        now: dt.datetime,
        error: str | None = None,
    ) -> bool:
        """Moves the job only if it is still in `current`. False if someone moved it first."""
        ...

    async def heartbeat(self, job_id: str, now: dt.datetime) -> None: ...

    async def set_progress(
        self, job_id: str, progress: dict[str, Any], now: dt.datetime
    ) -> None: ...

    async def add_warning(self, job_id: str, text: str) -> None: ...

    async def add_usage(
        self, job_id: str, tokens_in: int, tokens_out: int, cost: Decimal
    ) -> None: ...

    async def list_running(self) -> list[JobSnapshot]: ...


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class JobHandle:
    """What a job function gets: report progress, warnings and LLM usage."""

    def __init__(
        self, store: JobStore, job_id: str, now: Callable[[], dt.datetime] = utcnow
    ) -> None:
        self.store = store
        self.job_id = job_id
        self._now = now

    async def progress(self, **data: Any) -> None:
        await self.store.set_progress(self.job_id, data, self._now())

    async def warn(self, text: str) -> None:
        await self.store.add_warning(self.job_id, text)

    async def usage(self, tokens_in: int, tokens_out: int, cost: Decimal) -> None:
        await self.store.add_usage(self.job_id, tokens_in, tokens_out, cost)


def sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def stream_job_events(
    load: Callable[[], Awaitable[JobSnapshot | None]], *, poll_seconds: float
) -> AsyncIterator[str]:
    """Server-sent events for one job: a `progress` event each time the progress changes,
    `status` events as the status changes, and a final `status` event when it ends."""
    last_status: str | None = None
    last_progress: dict[str, Any] = {}
    while True:
        snap = await load()
        if snap is None:
            yield sse_event("status", {"status": "missing", "error": None})
            return
        if snap.progress and snap.progress != last_progress:
            last_progress = snap.progress
            yield sse_event("progress", snap.progress)
        if snap.status in TERMINAL:
            yield sse_event("status", {"status": snap.status, "error": snap.error})
            return
        if snap.status != last_status:
            last_status = snap.status
            yield sse_event("status", {"status": snap.status, "error": None})
        await asyncio.sleep(poll_seconds)
