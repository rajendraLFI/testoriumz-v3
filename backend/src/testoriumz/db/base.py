"""Base class, tenant columns and the two table helpers every module uses."""

import datetime as dt
import re
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, MetaData, Select, Text, Uuid, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from testoriumz.api.context import RequestContext
from testoriumz.ids import new_id

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class TenantMixin:
    """Columns on every project row. `project_id` is text: V3 writes `str(projects.id)`."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(Text)
    project_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")
_VALUE = re.compile(r"[A-Za-z0-9_.:-]+")


def _in(column: str, values: Iterable[str]) -> CheckConstraint:
    """`column IN (...)` as a named check constraint: the project's way to store enums."""
    allowed = list(values)
    if not _IDENTIFIER.fullmatch(column):
        raise ValueError(f"Not a column name: {column!r}")
    if not allowed or not all(_VALUE.fullmatch(v) for v in allowed):
        raise ValueError(f"Enum values must be simple words: {allowed!r}")
    quoted = ", ".join(f"'{v}'" for v in allowed)
    return CheckConstraint(f"{column} IN ({quoted})", name=f"{column}_allowed")


def _fk(target: str) -> ForeignKey:
    """A foreign key that refuses to delete a row still referred to."""
    return ForeignKey(target, ondelete="RESTRICT")


def scoped_select[M: TenantMixin](model: type[M], ctx: RequestContext) -> Select[M]:
    """`SELECT model` limited to the request's tenant and project. Start every query here."""
    table: Any = model
    return select(model).where(table.tenant_id == ctx.tenant_id, table.project_id == ctx.project_id)
