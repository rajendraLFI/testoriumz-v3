"""An in-memory DocumentStore for tests. It follows the same contract as the database,
and keeps the audit rows it would write in `audit`."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from typing import Any

from testoriumz.errors import ConflictError
from testoriumz.modules.document_understanding.stages.s02_parse.blocks import Block
from testoriumz.modules.documents.store import (
    DocumentRecord,
    NewVersion,
    ParseStatus,
    ReviewTarget,
    VersionCheck,
    VersionRecord,
    review_status_after_parse,
)
from testoriumz.modules.documents.versions import KnownVersion, title_stem


def _order(record: DocumentRecord | VersionRecord) -> tuple[dt.datetime, str]:
    return record.created_at, record.id


class MemoryDocumentStore:
    def __init__(self) -> None:
        self.documents: dict[str, DocumentRecord] = {}
        self.versions: dict[str, VersionRecord] = {}
        self.blocks: dict[str, list[Block]] = {}
        self.audit: list[dict[str, Any]] = []

    def _audit(
        self,
        version: VersionRecord,
        action: str,
        actor_id: str,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
    ) -> None:
        self.audit.append(
            {
                "tenant_id": version.tenant_id,
                "project_id": version.project_id,
                "actor_id": actor_id,
                "action": action,
                "item_kind": "document_version",
                "item_id": version.id,
                "before": before,
                "after": after,
            }
        )

    def _live(self, tenant_id: str, project_id: str) -> list[VersionRecord]:
        return sorted(
            (
                v
                for v in self.versions.values()
                if (v.tenant_id, v.project_id) == (tenant_id, project_id) and v.deleted_at is None
            ),
            key=_order,
        )

    async def list_documents(self, tenant_id: str, project_id: str) -> list[DocumentRecord]:
        with_versions = {v.document_id for v in self._live(tenant_id, project_id)}
        return sorted((self.documents[d] for d in with_versions), key=_order)

    async def get_document(
        self, tenant_id: str, project_id: str, document_id: str
    ) -> DocumentRecord | None:
        document = self.documents.get(document_id)
        if document is None or (document.tenant_id, document.project_id) != (
            tenant_id,
            project_id,
        ):
            return None
        return document

    async def known_versions(self, tenant_id: str, project_id: str) -> list[KnownVersion]:
        return [
            KnownVersion(v.document_id, v.file_name, v.number, v.sha256)
            for v in self._live(tenant_id, project_id)
        ]

    async def find_version_by_sha(
        self, tenant_id: str, project_id: str, sha256: str
    ) -> VersionRecord | None:
        return next((v for v in self._live(tenant_id, project_id) if v.sha256 == sha256), None)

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
        if new_title is not None:
            self.documents[version.document_id] = DocumentRecord(
                id=version.document_id,
                tenant_id=tenant_id,
                project_id=project_id,
                title=new_title,
                title_stem=title_stem(new_title),
                created_by=actor_id,
                created_at=now,
            )
        elif await self.get_document(tenant_id, project_id, version.document_id) is None:
            raise LookupError("No such document")
        numbers = [v.number for v in self.versions.values() if v.document_id == version.document_id]
        record = VersionRecord(
            id=version.id,
            tenant_id=tenant_id,
            project_id=project_id,
            document_id=version.document_id,
            number=max(numbers, default=0) + 1,
            sha256=version.sha256,
            file_key=version.file_key,
            file_name=version.file_name,
            media_type=version.media_type,
            size=version.size,
            pages=None,
            parse_status="queued",
            review_status="clear",
            quarantine_reasons=(),
            parser={},
            job_id=version.job_id,
            uploaded_by=version.uploaded_by,
            created_at=now,
            deleted_at=None,
        )
        self.versions[record.id] = record
        self._audit(record, "document_version.uploaded", actor_id, None, {"number": record.number})
        return record

    async def list_versions(
        self, tenant_id: str, project_id: str, document_id: str
    ) -> list[VersionRecord]:
        return [v for v in self._live(tenant_id, project_id) if v.document_id == document_id]

    async def get_version(
        self, tenant_id: str, project_id: str, version_id: str
    ) -> VersionRecord | None:
        return next((v for v in self._live(tenant_id, project_id) if v.id == version_id), None)

    async def delete_version(
        self, *, tenant_id: str, project_id: str, version_id: str, actor_id: str, now: dt.datetime
    ) -> VersionRecord | None:
        version = await self.get_version(tenant_id, project_id, version_id)
        if version is None:
            return None
        siblings = await self.list_versions(tenant_id, project_id, version.document_id)
        if version.number != max(v.number for v in siblings):
            raise ConflictError("not_newest", "Only the newest version can be deleted")
        deleted = replace(version, deleted_at=now)
        self.versions[version_id] = deleted
        self._audit(deleted, "document_version.deleted", actor_id, None, {"deleted_at": str(now)})
        return deleted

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
        version = await self.get_version(tenant_id, project_id, version_id)
        if version is None:
            return None
        if check is not None:
            check(version)
        if version.review_status != "quarantined":
            raise ConflictError("not_quarantined", "This version is not in quarantine")
        reviewed = replace(version, review_status=target)
        self.versions[version_id] = reviewed
        self._audit(
            reviewed,
            f"document_version.{target}",
            actor_id,
            {"review_status": version.review_status},
            {"review_status": target},
        )
        return reviewed

    async def list_blocks(
        self, tenant_id: str, project_id: str, version_id: str, *, after: int, limit: int
    ) -> list[Block]:
        if await self.get_version(tenant_id, project_id, version_id) is None:
            return []
        return [b for b in self.blocks.get(version_id, []) if b.position > after][:limit]

    async def get_version_by_id(self, version_id: str) -> VersionRecord | None:
        return self.versions.get(version_id)

    async def set_parse_status(self, version_id: str, status: ParseStatus) -> None:
        version = self.versions.get(version_id)
        if version is not None:
            self.versions[version_id] = replace(version, parse_status=status)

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
        version = self.versions.get(version_id)
        if version is None:
            return None
        self.blocks[version_id] = list(blocks)
        saved = replace(
            version,
            pages=pages,
            parser=dict(parser),
            parse_status=parse_status,
            review_status=review_status_after_parse(quarantine_reasons),
            quarantine_reasons=tuple(quarantine_reasons),
        )
        self.versions[version_id] = saved
        return saved
