import asyncio
import datetime as dt
import functools
import json
from collections.abc import Callable
from dataclasses import replace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from testoriumz.jobs.celery_app import (
    DEMO_TASK_NAME,
    QUEUES,
    SWEEP_TASK_NAME,
    demo_job,
    run_job,
    sweep_stuck,
)
from testoriumz.jobs.celery_app import app as celery
from testoriumz.jobs.memory import MemoryJobStore
from testoriumz.jobs.runs import JobHandle, JobSnapshot, sse_event
from testoriumz.platform.store import UserRecord

SignIn = Callable[..., tuple[TestClient, UserRecord]]

NOW = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.UTC)


def _clock() -> dt.datetime:
    return NOW


async def _new_job(store: MemoryJobStore, kind: str = "demo") -> str:
    snap = await store.create(tenant_id="t1", project_id="p1", kind=kind, created_by="u1", now=NOW)
    return snap.id


async def test_run_job_moves_queued_running_succeeded() -> None:
    store = MemoryJobStore()
    job_id = await _new_job(store)

    async def work(handle: JobHandle) -> None:
        await handle.progress(step=1, total=1)

    assert await run_job(store, job_id, work, heartbeat_every=60, now=_clock) == "succeeded"
    snap = await store.get(job_id)
    assert snap is not None
    assert store.history[job_id] == ["queued", "running", "succeeded"]
    assert snap.progress == {"step": 1, "total": 1}
    assert snap.started_at == NOW and snap.finished_at == NOW and snap.error is None


async def test_a_failing_job_ends_failed_and_the_worker_keeps_going() -> None:
    store = MemoryJobStore()
    bad, good = await _new_job(store), await _new_job(store)

    async def explode(handle: JobHandle) -> None:
        raise ValueError("boom")

    async def fine(handle: JobHandle) -> None:
        return None

    assert await run_job(store, bad, explode, heartbeat_every=60, now=_clock) == "failed"
    snap = await store.get(bad)
    assert snap is not None and snap.status == "failed"
    assert snap.error == "ValueError: boom"
    assert await run_job(store, good, fine, heartbeat_every=60, now=_clock) == "succeeded"


async def test_a_database_error_while_recording_a_failure_does_not_crash() -> None:
    store = MemoryJobStore()
    job_id = await _new_job(store)
    store.fail_on_status = "failed"

    async def explode(handle: JobHandle) -> None:
        raise ValueError("boom")

    assert await run_job(store, job_id, explode, heartbeat_every=60, now=_clock) is None


async def test_a_finished_job_is_not_run_again() -> None:
    store = MemoryJobStore()
    job_id = await _new_job(store)
    calls: list[str] = []

    async def work(handle: JobHandle) -> None:
        calls.append("ran")

    await run_job(store, job_id, work, heartbeat_every=60, now=_clock)
    assert await run_job(store, job_id, work, heartbeat_every=60, now=_clock) == "succeeded"
    assert calls == ["ran"]


async def test_heartbeat_is_written_while_the_job_runs() -> None:
    store = MemoryJobStore()
    job_id = await _new_job(store)

    async def slow(handle: JobHandle) -> None:
        await asyncio.sleep(0.05)

    await run_job(store, job_id, slow, heartbeat_every=0.01, now=_clock)
    assert store.heartbeats[job_id] >= 2


async def test_sweeper_fails_stuck_jobs_only() -> None:
    store = MemoryJobStore()
    stuck, fresh = await _new_job(store), await _new_job(store)
    for job_id in (stuck, fresh):
        await store.transition(job_id, "queued", "running", now=NOW)
    await store.heartbeat(stuck, NOW - dt.timedelta(minutes=11))

    failed = await sweep_stuck(store, now=NOW, stale_after=dt.timedelta(minutes=10))
    assert failed == [stuck]
    stuck_snap, fresh_snap = await store.get(stuck), await store.get(fresh)
    assert stuck_snap is not None and stuck_snap.status == "failed"
    assert stuck_snap.error == "heartbeat_lost"
    assert fresh_snap is not None and fresh_snap.status == "running"


async def test_demo_job_reports_progress_and_can_fail_on_purpose() -> None:
    store = MemoryJobStore()
    ok, bad = await _new_job(store), await _new_job(store)
    demo = functools.partial(demo_job, steps=3, fail=False, step_seconds=0)
    assert await run_job(store, ok, demo, heartbeat_every=60, now=_clock) == "succeeded"
    assert store.progress_log[ok] == [
        {"step": 1, "total": 3},
        {"step": 2, "total": 3},
        {"step": 3, "total": 3},
    ]
    failing = functools.partial(demo_job, steps=3, fail=True, step_seconds=0)
    assert await run_job(store, bad, failing, heartbeat_every=60, now=_clock) == "failed"
    snap = await store.get(bad)
    assert snap is not None and snap.error == "RuntimeError: Demo failure requested"


def test_celery_has_three_queues_routes_and_the_sweeper_schedule() -> None:
    assert set(QUEUES) == {"documents", "ai", "execution"}
    assert {q.name for q in celery.conf.task_queues} == {"documents", "ai", "execution"}
    assert celery.amqp.router.route({}, DEMO_TASK_NAME)["queue"].name == "ai"
    assert celery.amqp.router.route({}, "documents.parse")["queue"].name == "documents"
    assert celery.amqp.router.route({}, "execution.run")["queue"].name == "execution"
    schedule = celery.conf.beat_schedule["sweep-stuck-jobs"]
    assert schedule["task"] == SWEEP_TASK_NAME and schedule["schedule"] == 60.0


def test_each_queue_has_its_own_exchange_and_routing_key() -> None:
    """A task routed to one queue must never be delivered to another queue's workers."""
    for queue in celery.conf.task_queues:
        assert (queue.exchange.name, queue.routing_key) == (queue.name, queue.name)
    for task_name, queue_name in [
        (DEMO_TASK_NAME, "ai"),
        ("documents.parse", "documents"),
        ("execution.run", "execution"),
    ]:
        queue = celery.amqp.router.route({}, task_name)["queue"]
        assert (queue.exchange.name, queue.routing_key) == (queue_name, queue_name)


def test_sse_event_format() -> None:
    assert sse_event("progress", {"step": 1}) == 'event: progress\ndata: {"step": 1}\n\n'


def _events(text: str) -> list[tuple[str, dict[str, object]]]:
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


class _ScriptedStore(MemoryJobStore):
    """Returns the scripted snapshots one by one, as if a worker were moving the job."""

    def __init__(self, snapshots: list[JobSnapshot]) -> None:
        super().__init__()
        self._snapshots = snapshots

    async def get_scoped(self, job_id: str, tenant_id: str, project_id: str) -> JobSnapshot | None:
        if len(self._snapshots) > 1:
            return self._snapshots.pop(0)
        return self._snapshots[0]


def test_events_stream_progress_then_a_final_status(app: FastAPI, sign_in: SignIn) -> None:
    client, _ = sign_in("admin")
    base = JobSnapshot(
        id="j1", tenant_id="default", project_id="none", kind="demo", status="running",
        progress={}, warnings=[], error=None, created_at=NOW, started_at=NOW,
        finished_at=None, heartbeat_at=NOW,
    )  # fmt: skip
    app.state.job_store = _ScriptedStore([
        base,
        base,
        replace(base, progress={"step": 1, "total": 2}),
        replace(base, progress={"step": 2, "total": 2}),
        replace(base, status="succeeded", progress={"step": 2, "total": 2}),
    ])  # fmt: skip
    response = client.get("/api/jobs/j1/events")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert [e for e in events if e[0] == "progress"] == [
        ("progress", {"step": 1, "total": 2}),
        ("progress", {"step": 2, "total": 2}),
    ]
    assert events[-1] == ("status", {"status": "succeeded", "error": None})


def test_events_for_another_tenants_job_are_not_found(
    sign_in: SignIn, job_store: MemoryJobStore
) -> None:
    client, _ = sign_in("admin")
    snap = asyncio.run(
        job_store.create(tenant_id="other", project_id="none", kind="demo", created_by="x", now=NOW)
    )
    assert client.get(f"/api/jobs/{snap.id}/events").status_code == 404
    assert client.get(f"/api/jobs/{snap.id}").status_code == 404


def test_demo_route_queues_a_job(
    sign_in: SignIn,
    job_store: MemoryJobStore,
    enqueued: list[tuple[str, dict[str, object]]],
) -> None:
    client, _ = sign_in("admin")
    response = client.post("/api/jobs/demo", json={"fail": True, "steps": 3})
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued" and body["kind"] == "demo"
    assert enqueued == [(DEMO_TASK_NAME, {"job_id": body["id"], "fail": True, "steps": 3})]
    assert client.get(f"/api/jobs/{body['id']}").json()["status"] == "queued"
