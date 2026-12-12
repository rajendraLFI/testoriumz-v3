"""Platform tables (Tasks 1.3 and 1.6; decision 0004): users, sessions, projects, members,
environments and idempotency keys.

Users, sessions, projects and members are platform-wide, so they are not scoped to a
project. Environments belong to a project and use `TenantMixin`: their `project_id` is
the text form of `projects.id`, like every other project row.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from testoriumz.db.base import Base, TenantMixin, _fk, _in, utcnow
from testoriumz.ids import new_id
from testoriumz.platform.capabilities import ROLES

USER_STATUSES: tuple[str, ...] = ("pending", "active", "disabled")

TZ = DateTime(timezone=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(Text)
    # Trimmed and lower-cased by the app before it is stored or looked up (0004, A1).
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(TZ, default=utcnow)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, _fk("users.id"))
    approved_at: Mapped[dt.datetime | None] = mapped_column(TZ)

    __table_args__ = (
        UniqueConstraint("tenant_id", "email"),
        _in("role", ROLES),
        _in("status", USER_STATUSES),
    )


class UserSession(Base):
    """The cookie holds the token; this row holds only its SHA-256 (0004, A4)."""

    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("users.id"))
    token_digest: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(TZ, default=utcnow)
    last_seen_at: Mapped[dt.datetime] = mapped_column(TZ, default=utcnow)
    expires_at: Mapped[dt.datetime] = mapped_column(TZ)

    __table_args__ = (
        # "End all of this user's sessions" and the daily clean-up of expired rows.
        Index("ix_user_sessions_user_id", "user_id"),
        Index("ix_user_sessions_expires_at", "expires_at"),
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    base_url: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("users.id"))
    created_at: Mapped[dt.datetime] = mapped_column(TZ, default=utcnow)
    archived_at: Mapped[dt.datetime | None] = mapped_column(TZ)
    # Mask personal data and secrets before AI calls (decision 0003, M5). Admins only
    # turn it off.
    privacy_mask: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    __table_args__ = (Index("ix_projects_tenant_id", "tenant_id"),)


class ProjectMember(Base):
    """Admins are not listed here: they reach every project (0004, A9)."""

    __tablename__ = "project_members"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("projects.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("users.id"))
    added_by: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("users.id"))
    added_at: Mapped[dt.datetime] = mapped_column(TZ, default=utcnow)

    __table_args__ = (
        UniqueConstraint("project_id", "user_id"),
        # "Which projects is this user in?" for the project list.
        Index("ix_project_members_user_id", "user_id"),
    )


class ProjectEnvironment(TenantMixin, Base):
    """A place the tests run against (e.g. UAT). `restricted` is set by admins only
    (R1.12) and used by V6 and V11."""

    __tablename__ = "project_environments"

    name: Mapped[str] = mapped_column(Text)
    base_url: Mapped[str] = mapped_column(Text)
    restricted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    __table_args__ = (UniqueConstraint("project_id", "name"),)


class IdempotencyKey(Base):
    """A write's `Idempotency-Key` and its stored answer, kept for 24 hours (Task 1.6).
    `status_code` is null while the first request is still running."""

    __tablename__ = "idempotency_keys"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("users.id"))
    key: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    body_hash: Mapped[str] = mapped_column(Text)
    status_code: Mapped[int | None] = mapped_column(Integer)
    response: Mapped[Any] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(TZ, default=utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "key"),
        # The daily clean-up deletes keys older than 24 hours.
        Index("ix_idempotency_keys_created_at", "created_at"),
    )
