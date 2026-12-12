"""The DocumentStore on Postgres. Each call is one short transaction of its own; the
changes a person makes write their audit row in the same transaction."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, cast

from sqlalchemy import Select, delete, exists, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from testoriumz.audit import audit_row
from testoriumz.errors import ConflictError
from testoriumz.modules.document_understanding.stages.s02_parse.blocks import Block, BlockKind
from testoriumz.modules.documents.models import Document, DocumentBlock, DocumentVersion
from testoriumz.modules.documents.store import (
    DocumentRecord,
    NewVersion,
    ParseStatus,
    ReviewStatus,
    ReviewTarget,
    VersionCheck,
    VersionRecord,
    review_status_after_parse,
)
from testoriumz.modules.documents.versions import KnownVersion, title_stem


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _document(row: Document) -> DocumentRecord:
    return DocumentRecord(
        id=str(row.id),
        tenant_id=row.tenant_id,
        project_id=row.project_id,
        title=row.title,
        title_stem=row.title_stem,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _version(row: DocumentVersion) -> VersionRecord:
    return VersionRecord(
        id=str(row.id),
        tenant_id=row.tenant_id,
        project_id=row.project_id,
        document_id=str(row.document_id),
        number=row.number,
        sha256=row.sha256,
        file_key=row.file_key,
        file_name=row.file_name,
        media_type=row.media_type,
        size=row.size,
        pages=row.pages,
        parse_status=cast(ParseStatus, row.parse_status),
        review_status=cast(ReviewStatus, row.review_status),
        quarantine_reasons=tuple(row.quarantine_reasons or ()),
        parser=dict(row.parser or {}),
        job_id=row.job_id,
        uploaded_by=row.uploaded_by,
        created_at=row.created_at,
        deleted_at=row.deleted_at,
    )


def _block(row: DocumentBlock) -> Block:
    return Block(
        position=row.position,
        kind=cast(BlockKind, row.kind),
        text=row.text,
        page=row.page,
        path=tuple(row.path or ()),
        start=row.start,
        end=row.end,
        level=row.level,
        flags=tuple(row.flags or ()),
    )


def _live(tenant_id: str, project_id: str) -> Select[DocumentVersion]:
    return (
        select(DocumentVersion)
        .where(
            DocumentVersion.tenant_id == tenant_id,
            DocumentVersion.project_id == project_id,
            DocumentVersion.deleted_at.is_(None),
        )
        .order_by(DocumentVersion.created_at, DocumentVersion.id)
    )


def _audit(
    session: AsyncSession,
    version: DocumentVersion,
    action: str,
    actor_id: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    session.add(
        audit_row(
            tenant_id=version.tenant_id,
            project_id=version.project_id,
            actor_id=actor_id,
            action=action,
            item_kind="document_version",
            item_id=str(version.id),
            before=before,
            after=after,
        )
    )


class SqlDocumentStore:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def list_documents(self, tenant_id: str, project_id: str) -> list[DocumentRecord]:
        live = exists().where(
            DocumentVersion.document_id == Document.id, DocumentVersion.deleted_at.is_(None)
        )
        query = (
            select(Document)
            .where(Document.tenant_id == tenant_id, Document.project_id == project_id, live)
            .order_by(Document.created_at, Document.id)
        )
        async with self._sessionmaker() as session:
            return [_document(row) for row in (await session.execute(query)).scalars()]

    async def get_document(
        self, tenant_id: str, project_id: str, document_id: str
    ) -> DocumentRecord | None:
        key = _uuid(document_id)
        if key is None:
            return None
        async with self._sessionmaker() as session:
            row = await session.get(Document, key)
            if row is None or (row.tenant_id, row.project_id) != (tenant_id, project_id):
                return None
            return _document(row)

    async def known_versions(self, tenant_id: str, project_id: str) -> list[KnownVersion]:
        async with self._sessionmaker() as session:
            rows = (await session.execute(_live(tenant_id, project_id))).scalars()
            return [KnownVersion(str(r.document_id), r.file_name, r.number, r.sha256) for r in rows]

    async def find_version_by_sha(
        self, tenant_id: str, project_id: str, sha256: str
    ) -> VersionRecord | None:
        query = _live(tenant_id, project_id).where(DocumentVersion.sha256 == sha256).limit(1)
        async with self._sessionmaker() as session:
            row = (await session.execute(query)).scalar_one_or_none()
            return _version(row) if row else None

    async def add_version(
        self,
        *,
        tenant_id: str,
        project_id: str,
        version: NewVersion,
        new_title: str | None,
        actor_id: str,
        now: dt.datetime,
    ) -> VersionRecord:
        document_id = _uuid(version.document_id)
        version_id = _uuid(version.id)
        if document_id is None or version_id is None:
            raise LookupError("No such document")
        async with self._sessionmaker() as session, session.begin():
            if new_title is not None:
                session.add(
                    Document(
                        id=document_id,
                        tenant_id=tenant_id,
                        project_id=project_id,
                        title=new_title,
                        title_stem=title_stem(new_title),
                        created_by=actor_id,
                        created_at=now,
                    )
                )
                await session.flush()
            else:
                # The lock makes two uploads to one document take numbers one at a time.
                document = await session.get(Document, document_id, with_for_update=True)
                if document is None or (document.tenant_id, document.project_id) != (
                    tenant_id,
                    project_id,
                ):
                    raise LookupError("No such document")
            highest = await session.scalar(
                select(func.max(DocumentVersion.number)).where(
                    DocumentVersion.document_id == document_id
                )
            )
            row = DocumentVersion(
                id=version_id,
                tenant_id=tenant_id,
                project_id=project_id,
                document_id=document_id,
                number=(highest or 0) + 1,
                sha256=version.sha256,
                file_key=version.file_key,
                file_name=version.file_name,
                media_type=version.media_type,
                size=version.size,
                pages=None,
                parse_status="queued",
                review_status="clear",
                quarantine_reasons=[],
                parser={},
                job_id=version.job_id,
                uploaded_by=version.uploaded_by,
                created_at=now,
                deleted_at=None,
            )
            session.add(row)
            _audit(
                session, row, "document_version.uploaded", actor_id, None, {"number": row.number}
            )
            await session.flush()
            return _version(row)

    async def list_versions(
        self, tenant_id: str, project_id: str, document_id: str
    ) -> list[VersionRecord]:
        key = _uuid(document_id)
        if key is None:
            return []
        query = _live(tenant_id, project_id).where(DocumentVersion.document_id == key)
        async with self._sessionmaker() as session:
            return [_version(row) for row in (await session.execute(query)).scalars()]

    async def _locked(
        self, session: AsyncSession, tenant_id: str, project_id: str, version_id: str
    ) -> DocumentVersion | None:
        key = _uuid(version_id)
        if key is None:
            return None
        query = _live(tenant_id, project_id).where(DocumentVersion.id == key).with_for_update()
        return (await session.execute(query)).scalar_one_or_none()

    async def get_version(
        self, tenant_id: str, project_id: str, version_id: str
    ) -> VersionRecord | None:
        key = _uuid(version_id)
        if key is None:
            return None
        query = _live(tenant_id, project_id).where(DocumentVersion.id == key)
        async with self._sessionmaker() as session:
            row = (await session.execute(query)).scalar_one_or_none()
            return _version(row) if row else None

    async def delete_version(
        self, *, tenant_id: str, project_id: str, version_id: str, actor_id: str, now: dt.datetime
    ) -> VersionRecord | None:
        async with self._sessionmaker() as session, session.begin():
            row = await self._locked(session, tenant_id, project_id, version_id)
            if row is None:
                return None
            # Lock the document too, so two deletes of one document go one at a time.
            await session.get(Document, row.document_id, with_for_update=True)
            newest = await session.scalar(
                select(func.max(DocumentVersion.number)).where(
                    DocumentVersion.document_id == row.document_id,
                    DocumentVersion.deleted_at.is_(None),
                )
            )
            if row.number != newest:
                raise ConflictError("not_newest", "Only the newest version can be deleted")
            row.deleted_at = now
            _audit(
                session, row, "document_version.deleted", actor_id, None, {"deleted_at": str(now)}
            )
            return _version(row)

    async def review_version(
        self,
        *,
        tenant_id: str,
        project_id: str,
        version_id: str,
        target: ReviewTarget,
        actor_id: str,
        now: dt.datetime,
        check: VersionCheck | None = None,
    ) -> VersionRecord | None:
        async with self._sessionmaker() as session, session.begin():
            row = await self._locked(session, tenant_id, project_id, version_id)
            if row is None:
                return None
            if check is not None:
                check(_version(row))
            if row.review_status != "quarantined":
                raise ConflictError("not_quarantined", "This version is not in quarantine")
            before = row.review_status
            row.review_status = target
            _audit(
                session,
                row,
                f"document_version.{target}",
                actor_id,
                {"review_status": before},
                {"review_status": target},
            )
            return _version(row)

    async def list_blocks(
        self, tenant_id: str, project_id: str, version_id: str, *, after: int, limit: int
    ) -> list[Block]:
        key = _uuid(version_id)
        if key is None:
            return []
        query = (
            select(DocumentBlock)
            .join(DocumentVersion, DocumentVersion.id == DocumentBlock.document_version_id)
            .where(
                DocumentBlock.document_version_id == key,
                DocumentVersion.tenant_id == tenant_id,
                DocumentVersion.project_id == project_id,
                DocumentVersion.deleted_at.is_(None),
                DocumentBlock.position > after,
            )
            .order_by(DocumentBlock.position)
            .limit(limit)
        )
        async with self._sessionmaker() as session:
            return [_block(row) for row in (await session.execute(query)).scalars()]

    async def get_version_by_id(self, version_id: str) -> VersionRecord | None:
        key = _uuid(version_id)
        if key is None:
            return None
        async with self._sessionmaker() as session:
            row = await session.get(DocumentVersion, key)
            return _version(row) if row else None

    async def set_parse_status(self, version_id: str, status: ParseStatus) -> None:
        key = _uuid(version_id)
        if key is None:
            return
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(DocumentVersion).where(DocumentVersion.id == key).values(parse_status=status)
            )

    async def save_parse_result(
        self,
        version_id: str,
        *,
        blocks: list[Block],
        pages: int | None,
        parser: dict[str, Any],
        parse_status: ParseStatus,
        quarantine_reasons: list[str],
    ) -> VersionRecord | None:
        key = _uuid(version_id)
        if key is None:
            return None
        async with self._sessionmaker() as session, session.begin():
            row = await session.get(DocumentVersion, key, with_for_update=True)
            if row is None:
                return None
            await session.execute(
                delete(DocumentBlock).where(DocumentBlock.document_version_id == key)
            )
            if blocks:
                await session.execute(
                    insert(DocumentBlock),
                    [
                        {
                            "tenant_id": row.tenant_id,
                            "project_id": row.project_id,
                            "document_version_id": key,
                            "position": b.position,
                            "kind": b.kind,
                            "text": b.text,
                            "page": b.page,
                            "path": list(b.path),
                            "level": b.level,
                            "start": b.start,
                            "end": b.end,
                            "flags": list(b.flags),
                        }
                        for b in blocks
                    ],
                )
            row.pages = pages
            row.parser = dict(parser)
            row.parse_status = parse_status
            row.review_status = review_status_after_parse(quarantine_reasons)
            row.quarantine_reasons = list(quarantine_reasons)
            return _version(row)
