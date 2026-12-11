"""An in-memory JobStore for tests. It records every status and progress change."""

import datetime as dt
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from typing import Any

from testoriumz.ids import new_id
from testoriumz.jobs.runs import TERMINAL, JobSnapshot, JobStatus


class MemoryJobStore:
    def __init__(self) -> None:
        self.jobs: dict[str, JobSnapshot] = {}
        self.history: dict[str, list[str]] = defaultdict(list)
        self.progress_log: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.heartbeats: dict[str, int] = defaultdict(int)
        self.usage: dict[str, tuple[int, int, Decimal]] = {}
        # Set to a status to make moving a job to it raise, like a database error.
        self.fail_on_status: str | None = None

    async def create(
        self, *, tenant_id: str, project_id: str, kind: str, created_by: str, now: dt.datetime
    ) -> JobSnapshot:
        snap = JobSnapshot(
            id=str(new_id()),
            tenant_id=tenant_id,
            project_id=project_id,
            kind=kind,
            status="queued",
            progress={},
            warnings=[],
            error=None,
            created_at=now,
            started_at=None,
            finished_at=None,
            heartbeat_at=None,
        )
        self.jobs[snap.id] = snap
        self.history[snap.id].append("queued")
        return snap

    async def get(self, job_id: str) -> JobSnapshot | None:
        return self.jobs.get(job_id)

    async def get_scoped(self, job_id: str, tenant_id: str, project_id: str) -> JobSnapshot | None:
        snap = self.jobs.get(job_id)
        if snap is None or (snap.tenant_id, snap.project_id) != (tenant_id, project_id):
            return None
        return snap

    async def transition(
        self,
        job_id: str,
        current: JobStatus,
        target: JobStatus,
        *,
        now: dt.datetime,
        error: str | None = None,
    ) -> bool:
        if target == self.fail_on_status:
            raise ConnectionError("database unavailable")
        snap = self.jobs.get(job_id)
        if snap is None or snap.status != current:
            return False
        changes: dict[str, Any] = {"status": target}
        if target == "running":
            changes |= {"started_at": now, "heartbeat_at": now}
        if target in TERMINAL:
            changes["finished_at"] = now
        if error is not None:
            changes["error"] = error
        self.jobs[job_id] = replace(snap, **changes)
        self.history[job_id].append(target)
        return True

    async def heartbeat(self, job_id: str, now: dt.datetime) -> None:
        snap = self.jobs[job_id]
        if snap.status == "running":
            self.jobs[job_id] = replace(snap, heartbeat_at=now)
            self.heartbeats[job_id] += 1

    async def set_progress(self, job_id: str, progress: dict[str, Any], now: dt.datetime) -> None:
        snap = self.jobs[job_id]
        if snap.status == "running":
            self.jobs[job_id] = replace(snap, progress=dict(progress), heartbeat_at=now)
            self.progress_log[job_id].append(dict(progress))

    async def add_warning(self, job_id: str, text: str) -> None:
        snap = self.jobs[job_id]
        self.jobs[job_id] = replace(snap, warnings=[*snap.warnings, text])

    async def add_usage(self, job_id: str, tokens_in: int, tokens_out: int, cost: Decimal) -> None:
        old_in, old_out, old_cost = self.usage.get(job_id, (0, 0, Decimal(0)))
        self.usage[job_id] = (old_in + tokens_in, old_out + tokens_out, old_cost + cost)

    async def list_running(self) -> list[JobSnapshot]:
        return [snap for snap in self.jobs.values() if snap.status == "running"]
