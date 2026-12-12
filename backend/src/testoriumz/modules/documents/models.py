"""Document tables (Task 3a.2; decision 0016, P3): documents, their versions, and the
blocks each version is read into."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import BigInteger, DateTime, Index, Integer, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from testoriumz.db.base import Base, TenantMixin, _fk, _in
from testoriumz.modules.documents.store import BLOCK_KINDS, PARSE_STATUSES, REVIEW_STATUSES


class Document(TenantMixin, Base):
    __tablename__ = "documents"

    title: Mapped[str] = mapped_column(Text)
    # The file name without extension, version marker and copy counter (versions.py).
    title_stem: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)

    __table_args__ = (Index("ix_documents_scope", "tenant_id", "project_id", "created_at"),)


class DocumentVersion(TenantMixin, Base):
    """One uploaded file. Stored files never change; a deleted version is hidden, and its
    row and file stay for audit (P1)."""

    __tablename__ = "document_versions"

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("documents.id"))
    number: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    file_key: Mapped[str] = mapped_column(Text)
    file_name: Mapped[str] = mapped_column(Text)
    media_type: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(BigInteger)
    pages: Mapped[int | None] = mapped_column(Integer)
    parse_status: Mapped[str] = mapped_column(Text, default="queued")
    review_status: Mapped[str] = mapped_column(Text, default="clear")
    quarantine_reasons: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Reader name and versions, settings, warnings and counts (P3, P4).
    parser: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    job_id: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[str] = mapped_column(Text)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("document_id", "number"),
        _in("parse_status", PARSE_STATUSES),
        _in("review_status", REVIEW_STATUSES),
        Index("ix_document_versions_scope", "tenant_id", "project_id", "created_at"),
        Index("ix_document_versions_sha256", "tenant_id", "project_id", "sha256"),
    )


class DocumentBlock(TenantMixin, Base):
    """A block's text equals the version text at [start, end) (R3a.2)."""

    __tablename__ = "blocks"

    document_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, _fk("document_versions.id"))
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    path: Mapped[list[str]] = mapped_column(JSONB, default=list)
    level: Mapped[int] = mapped_column(Integer, default=0)
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)

    __table_args__ = (
        UniqueConstraint("document_version_id", "position"),
        _in("kind", BLOCK_KINDS),
    )
