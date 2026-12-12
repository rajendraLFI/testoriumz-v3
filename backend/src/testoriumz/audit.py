"""Audit rows: who did what to which item, with before and after."""

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import DateTime, Index, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from testoriumz.api.context import RequestContext
from testoriumz.db.base import Base, utcnow
from testoriumz.ids import new_id
from testoriumz.logging_config import correlation_id_var


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(Text)
    project_id: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    item_kind: Mapped[str] = mapped_column(Text)
    item_id: Mapped[str] = mapped_column(Text)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    correlation_id: Mapped[str | None] = mapped_column(Text)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        Index("ix_audit_log_item", "tenant_id", "project_id", "item_kind", "item_id"),
        Index("ix_audit_log_at", "tenant_id", "project_id", "at"),
    )


def audit_row(
    *,
    tenant_id: str,
    project_id: str,
    actor_id: str,
    action: str,
    item_kind: str,
    item_id: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> AuditLog:
    """A new audit row for the current request (its correlation id); not yet added."""
    return AuditLog(
        id=new_id(),
        tenant_id=tenant_id,
        project_id=project_id,
        actor_id=actor_id,
        action=action,
        item_kind=item_kind,
        item_id=item_id,
        before=before,
        after=after,
        correlation_id=correlation_id_var.get(),
        at=utcnow(),
    )


def write_audit(
    session: AsyncSession,
    ctx: RequestContext,
    action: str,
    item_kind: str,
    item_id: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> AuditLog:
    """Adds the row to the caller's transaction, so it commits or rolls back with the change."""
    row = audit_row(
        tenant_id=ctx.tenant_id,
        project_id=ctx.project_id,
        actor_id=ctx.user_id,
        action=action,
        item_kind=item_kind,
        item_id=item_id,
        before=before,
        after=after,
    )
    session.add(row)
    return row
