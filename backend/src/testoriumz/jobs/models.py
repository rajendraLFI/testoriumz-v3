"""The `job_runs` table and the Postgres JobStore."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any, cast, get_args

from sqlalchemy import BigInteger, DateTime, Index, Numeric, Text, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from testoriumz.db.base import Base, TenantMixin, _in
from testoriumz.ids import new_id
from testoriumz.jobs.runs import TERMINAL, JobSnapshot, JobStatus

JOB_STATUSES: tuple[str, ...] = get_args(JobStatus)


class JobRun(TenantMixin, Base):
    __tablename__ = "job_runs"

    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="queued")
    progress: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column(BigInteger, default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, default=0)
    cost: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    created_by: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        _in("status", JOB_STATUSES),
        Index("ix_job_runs_scope", "tenant_id", "project_id", "created_at"),
        Index("ix_job_runs_status_heartbeat", "status", "heartbeat_at"),
    )


def _snapshot(row: JobRun) -> JobSnapshot:
    return JobSnapshot(
        id=str(row.id),
        tenant_id=row.tenant_id,
        project_id=row.project_id,
        kind=row.kind,
        status=cast(JobStatus, row.status),
        progress=dict(row.progress or {}),
        warnings=list(row.warnings or []),
        error=row.error,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        heartbeat_at=row.heartbeat_at,
    )


def _uuid(job_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(job_id)
    except ValueError:
        return None


class SqlJobStore:
    """Each call uses its own short transaction, so a worker never holds one open."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def create(
        self, *, tenant_id: str, project_id: str, kind: str, created_by: str, now: dt.datetime
    ) -> JobSnapshot:
        row = JobRun(
            id=new_id(),
            tenant_id=tenant_id,
            project_id=project_id,
            kind=kind,
            status="queued",
            progress={},
            warnings=[],
            tokens_in=0,
            tokens_out=0,
            cost=Decimal(0),
            created_by=created_by,
            created_at=now,
        )
        async with self._sessionmaker() as session, session.begin():
            session.add(row)
        return _snapshot(row)

    async def get(self, job_id: str) -> JobSnapshot | None:
        uid = _uuid(job_id)
        if uid is None:
            return None
        async with self._sessionmaker() as session:
            row = await session.get(JobRun, uid)
            return _snapshot(row) if row else None

    async def get_scoped(self, job_id: str, tenant_id: str, project_id: str) -> JobSnapshot | None:
        uid = _uuid(job_id)
        if uid is None:
            return None
        query = select(JobRun).where(
            JobRun.id == uid, JobRun.tenant_id == tenant_id, JobRun.project_id == project_id
        )
        async with self._sessionmaker() as session:
            row = (await session.execute(query)).scalar_one_or_none()
            return _snapshot(row) if row else None

    async def _update(self, job_id: str, *where: Any, **values: Any) -> int:
        uid = _uuid(job_id)
        if uid is None:
            return 0
        statement = update(JobRun).where(JobRun.id == uid, *where).values(**values)
        async with self._sessionmaker() as session, session.begin():
            result = cast(CursorResult[Any], await session.execute(statement))
            return result.rowcount

    async def transition(
        self,
        job_id: str,
        current: JobStatus,
        target: JobStatus,
        *,
        now: dt.datetime,
        error: str | None = None,
    ) -> bool:
        values: dict[str, Any] = {"status": target}
        if target == "running":
            values |= {"started_at": now, "heartbeat_at": now}
        if target in TERMINAL:
            values["finished_at"] = now
        if error is not None:
            values["error"] = error
        return await self._update(job_id, JobRun.status == current, **values) == 1

    async def heartbeat(self, job_id: str, now: dt.datetime) -> None:
        await self._update(job_id, JobRun.status == "running", heartbeat_at=now)

    async def set_progress(self, job_id: str, progress: dict[str, Any], now: dt.datetime) -> None:
        await self._update(
            job_id, JobRun.status == "running", progress=dict(progress), heartbeat_at=now
        )

    async def add_warning(self, job_id: str, text: str) -> None:
        uid = _uuid(job_id)
        if uid is None:
            return
        async with self._sessionmaker() as session, session.begin():
            query = select(JobRun).where(JobRun.id == uid).with_for_update()
            row = (await session.execute(query)).scalar_one_or_none()
            if row is not None:
                row.warnings = [*(row.warnings or []), text]

    async def add_usage(self, job_id: str, tokens_in: int, tokens_out: int, cost: Decimal) -> None:
        await self._update(
            job_id,
            tokens_in=JobRun.tokens_in + tokens_in,
            tokens_out=JobRun.tokens_out + tokens_out,
            cost=JobRun.cost + cost,
        )

    async def list_running(self) -> list[JobSnapshot]:
        async with self._sessionmaker() as session:
            rows = (
                await session.execute(select(JobRun).where(JobRun.status == "running"))
            ).scalars()
            return [_snapshot(row) for row in rows]
