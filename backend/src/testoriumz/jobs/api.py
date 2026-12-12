"""Job routes: read a job, follow it live (SSE), and the V0 demo job."""

import datetime as dt
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from testoriumz.api.deps import ContextDep
from testoriumz.errors import NotFoundError
from testoriumz.jobs.celery_app import DEMO_TASK_NAME
from testoriumz.jobs.runs import JobSnapshot, JobStatus, JobStore, stream_job_events, utcnow
from testoriumz.platform.context import require

router = APIRouter(tags=["jobs"])

Enqueue = Callable[[str, dict[str, Any]], None]


def get_job_store(request: Request) -> JobStore:
    store: JobStore = request.app.state.job_store
    return store


def get_enqueue(request: Request) -> Enqueue:
    enqueue: Enqueue = request.app.state.enqueue
    return enqueue


JobStoreDep = Annotated[JobStore, Depends(get_job_store)]
EnqueueDep = Annotated[Enqueue, Depends(get_enqueue)]


class JobOut(BaseModel):
    id: str
    kind: str
    status: JobStatus
    progress: dict[str, Any]
    warnings: list[str]
    error: str | None
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None

    @classmethod
    def of(cls, snap: JobSnapshot) -> JobOut:
        return cls(
            id=snap.id,
            kind=snap.kind,
            status=snap.status,
            progress=snap.progress,
            warnings=snap.warnings,
            error=snap.error,
            created_at=snap.created_at,
            started_at=snap.started_at,
            finished_at=snap.finished_at,
        )


class DemoJobIn(BaseModel):
    fail: bool = False
    steps: int = Field(default=5, ge=1, le=20)


async def _load(store: JobStore, job_id: str, ctx: ContextDep) -> JobSnapshot:
    snap = await store.get_scoped(job_id, ctx.tenant_id, ctx.project_id)
    if snap is None:
        raise NotFoundError("job_not_found", "No such job")
    return snap


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, ctx: ContextDep, store: JobStoreDep) -> JobOut:
    return JobOut.of(await _load(store, job_id, ctx))


@router.get("/jobs/{job_id}/events")
async def job_events(
    job_id: str, ctx: ContextDep, store: JobStoreDep, request: Request
) -> StreamingResponse:
    await _load(store, job_id, ctx)
    poll_seconds: float = request.app.state.settings.sse_poll_seconds

    async def load() -> JobSnapshot | None:
        return await store.get_scoped(job_id, ctx.tenant_id, ctx.project_id)

    return StreamingResponse(
        stream_job_events(load, poll_seconds=poll_seconds),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# Admins only (decision 0004, A11): it exists to check the job system.
@router.post("/jobs/demo", status_code=202, dependencies=[Depends(require("manage_users"))])
async def start_demo_job(
    body: DemoJobIn, ctx: ContextDep, store: JobStoreDep, enqueue: EnqueueDep
) -> JobOut:
    """Starts the demo job: progress step by step, and a forced failure if `fail` is true."""
    snap = await store.create(
        tenant_id=ctx.tenant_id,
        project_id=ctx.project_id,
        kind="demo",
        created_by=ctx.user_id,
        now=utcnow(),
    )
    enqueue(DEMO_TASK_NAME, {"job_id": snap.id, "fail": body.fail, "steps": body.steps})
    return JobOut.of(snap)
