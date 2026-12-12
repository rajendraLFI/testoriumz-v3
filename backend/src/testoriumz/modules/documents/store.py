"""What the document routes and the parse worker need from storage (decision 0016, P3).
Two versions: the database (`sql.py`) and memory for tests (`memory.py`). One contract
test (`tests/live/test_documents_store.py`) runs against both.

Ids are strings at this boundary; an id that is not a valid UUID finds nothing. Every
call that a person makes is scoped by tenant and project. The parse worker's calls
(`get_version_by_id`, `set_parse_status`, `save_parse_result`) take the version id only:
the worker got it from a job its own project queued.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol, get_args

from testoriumz.modules.document_understanding.stages.s02_parse.blocks import Block, BlockKind
from testoriumz.modules.documents.versions import KnownVersion

ParseStatus = Literal["queued", "parsing", "parsed", "requires_review", "failed"]
ReviewStatus = Literal["clear", "quarantined", "released", "rejected"]
ReviewTarget = Literal["released", "rejected"]
PARSE_STATUSES: tuple[str, ...] = get_args(ParseStatus)
REVIEW_STATUSES: tuple[str, ...] = get_args(ReviewStatus)
BLOCK_KINDS: tuple[str, ...] = get_args(BlockKind)


@dataclass(frozen=True)
class DocumentRecord:
    id: str
    tenant_id: str
    project_id: str
    title: str
    title_stem: str
    created_by: str
    created_at: dt.datetime


@dataclass(frozen=True)
class VersionRecord:
    id: str
    tenant_id: str
    project_id: str
    document_id: str
    number: int
    sha256: str
    file_key: str
    file_name: str
    media_type: str
    size: int
    pages: int | None
    parse_status: ParseStatus
    review_status: ReviewStatus
    quarantine_reasons: tuple[str, ...]
    parser: dict[str, Any]
    job_id: str | None
    uploaded_by: str
    created_at: dt.datetime
    deleted_at: dt.datetime | None


@dataclass(frozen=True)
class NewVersion:
    """An uploaded file, already stored under `file_key`."""

    id: str
    document_id: str
    sha256: str
    file_key: str
    file_name: str
    media_type: str
    size: int
    job_id: str | None
    uploaded_by: str


# Runs on the locked current row inside the change; raise to refuse it (a stale revision).
VersionCheck = Callable[[VersionRecord], None]


def review_status_after_parse(quarantine_reasons: list[str]) -> ReviewStatus:
    """A secret in the text puts the version in quarantine (0016, P6)."""
    return "quarantined" if quarantine_reasons else "clear"


class DocumentStore(Protocol):
    async def list_documents(self, tenant_id: str, project_id: str) -> list[DocumentRecord]:
        """Documents with at least one version that is not deleted, oldest first."""
        ...

    async def get_document(
        self, tenant_id: str, project_id: str, document_id: str
    ) -> DocumentRecord | None: ...

    async def known_versions(self, tenant_id: str, project_id: str) -> list[KnownVersion]:
        """Every version that is not deleted, for the upload decision."""
        ...

    async def find_version_by_sha(
        self, tenant_id: str, project_id: str, sha256: str
    ) -> VersionRecord | None:
        """The oldest version with this content that is not deleted."""
        ...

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
        """With `new_title`, creates the document `version.document_id` first. The number
        is one more than the document's highest, deleted versions included. Raises
        LookupError when the document does not exist in this project."""
        ...

    async def list_versions(
        self, tenant_id: str, project_id: str, document_id: str
    ) -> list[VersionRecord]:
        """Versions that are not deleted, oldest first."""
        ...

    async def get_version(
        self, tenant_id: str, project_id: str, version_id: str
    ) -> VersionRecord | None:
        """None when it is missing, deleted or in another project."""
        ...

    async def delete_version(
        self, *, tenant_id: str, project_id: str, version_id: str, actor_id: str, now: dt.datetime
    ) -> VersionRecord | None:
        """Hides the version (0016, P1). Raises ConflictError `not_newest` unless it is
        the document's newest version that is not deleted."""
        ...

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
        """Releases or rejects a quarantined version. `check` runs on the locked row
        first. Raises ConflictError `not_quarantined` from any other review status."""
        ...

    async def list_blocks(
        self, tenant_id: str, project_id: str, version_id: str, *, after: int, limit: int
    ) -> list[Block]:
        """Blocks with a position above `after`, in order, at most `limit`."""
        ...

    # the parse worker (Task 3a.3)
    async def get_version_by_id(self, version_id: str) -> VersionRecord | None: ...

    async def set_parse_status(self, version_id: str, status: ParseStatus) -> None: ...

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
        """Replaces the version's blocks and sets its parse and review status."""
        ...
