import uuid

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from testoriumz.api.context import RequestContext
from testoriumz.audit import AuditLog, write_audit
from testoriumz.db.all_models import Base
from testoriumz.db.base import _fk, _in, scoped_select
from testoriumz.jobs.models import JobRun
from testoriumz.logging_config import correlation_id_var

CTX = RequestContext("t1", "u1", "p1", "tester", frozenset())


def test_in_builds_a_named_check_constraint() -> None:
    check = _in("status", ["queued", "running"])
    assert str(check.sqltext) == "status IN ('queued', 'running')"
    assert check.name == "status_allowed"


@pytest.mark.parametrize("values", [[], ["it's"], ["a b"]])
def test_in_refuses_unsafe_or_empty_values(values: list[str]) -> None:
    with pytest.raises(ValueError):
        _in("status", values)


def test_fk_restricts_delete() -> None:
    assert _fk("users.id").ondelete == "RESTRICT"


def test_tenant_mixin_columns_and_id_default() -> None:
    columns = JobRun.__table__.c
    for name in ("id", "tenant_id", "project_id", "created_at"):
        assert name in columns
    assert columns["created_at"].type.timezone is True  # type: ignore[attr-defined]
    default = columns["id"].default
    assert default is not None
    made = default.arg(None)  # type: ignore[union-attr]
    assert isinstance(made, uuid.UUID) and made.version == 7


def test_scoped_select_filters_by_tenant_and_project() -> None:
    sql = str(
        scoped_select(JobRun, CTX).compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "job_runs.tenant_id = 't1'" in sql and "job_runs.project_id = 'p1'" in sql


def test_models_are_registered() -> None:
    assert {"job_runs", "audit_log"} <= set(Base.metadata.tables)


def test_write_audit_adds_a_row_with_the_correlation_id() -> None:
    session = AsyncSession()
    token = correlation_id_var.set("cid-1")
    try:
        row = write_audit(session, CTX, "approve", "requirement", "r1", {"s": "draft"}, {"s": "ok"})
    finally:
        correlation_id_var.reset(token)
    assert isinstance(row, AuditLog) and row in session.new
    assert (row.tenant_id, row.project_id, row.actor_id, row.action) == (
        "t1",
        "p1",
        "u1",
        "approve",
    )
    assert (row.item_kind, row.item_id, row.correlation_id) == ("requirement", "r1", "cid-1")
    assert (row.before, row.after) == ({"s": "draft"}, {"s": "ok"})
    assert row.at is not None and row.at.tzinfo is not None
