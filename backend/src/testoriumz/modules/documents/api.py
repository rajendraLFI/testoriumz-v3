"""Document routes (Task 3a.2; decision 0016): accepted types, upload, documents and
versions, blocks, download, delete, and release or reject from quarantine.

Routes with a project in the path are checked by `get_context`. The others
(`/documents/...`, `/document-versions/...`) take the project from `X-Project-Id`, which
the web app sends on project pages; an item of another project is simply not found.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import re
from typing import Annotated, Literal
from urllib.parse import quote

import structlog
from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, Response, UploadFile
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from testoriumz.api.deps import SettingsDep
from testoriumz.errors import (
    InvalidInputError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaError,
)
from testoriumz.ids import new_id
from testoriumz.jobs.api import EnqueueDep, JobStoreDep
from testoriumz.jobs.celery_app import PARSE_TASK_NAME
from testoriumz.modules.document_understanding.stages.s02_parse.blocks import Block, BlockKind
from testoriumz.modules.documents.filetypes import ALL_TYPES, FileType, check_file
from testoriumz.modules.documents.store import (
    DocumentRecord,
    DocumentStore,
    NewVersion,
    ParseStatus,
    ReviewStatus,
    ReviewTarget,
    VersionRecord,
)
from testoriumz.modules.documents.versions import UploadKind, decide_upload
from testoriumz.platform.context import ContextDep, PlatformStoreDep, require, utcnow
from testoriumz.platform.conventions import (
    DEFAULT_LIMIT,
    CursorQuery,
    LimitQuery,
    Page,
    check_revision,
    page_of,
    revision_of,
)
from testoriumz.platform.store import PlatformStore
from testoriumz.storage.files import FileStore

router = APIRouter(tags=["documents"])
log = structlog.get_logger(__name__)

READ_CHUNK = 1024 * 1024
MAX_FILE_NAME = 255
# The reading view asks for many blocks at a time; a block page may be larger than a list.
MAX_BLOCK_LIMIT = 1000
DEFAULT_BLOCK_LIMIT = 200
_PATH_PART = re.compile(r"^.*[\\/]")
# Problems of the file itself (filetypes.Problem) → status.
_TOO_LARGE = {"zip_too_large", "zip_too_many_parts"}

UploadChoice = Literal["auto", "new_document", "new_version"]
UploadOutcome = Literal["duplicate", "new_version", "new_document"]


def get_document_store(request: Request) -> DocumentStore:
    store: DocumentStore = request.app.state.document_store
    return store


def get_file_store(request: Request) -> FileStore:
    files: FileStore = request.app.state.object_store
    return files


DocumentStoreDep = Annotated[DocumentStore, Depends(get_document_store)]
FileStoreDep = Annotated[FileStore, Depends(get_file_store)]


# ---- answers ----------------------------------------------------------------------------


class FileTypeOut(BaseModel):
    key: str
    label: str
    extensions: list[str]
    media_type: str

    @classmethod
    def of(cls, file_type: FileType) -> FileTypeOut:
        return cls(
            key=file_type.key,
            label=file_type.label,
            extensions=list(file_type.extensions),
            media_type=file_type.media_type,
        )


class AcceptedTypesOut(BaseModel):
    types: list[FileTypeOut]
    max_bytes: int


class VersionOut(BaseModel):
    id: str
    document_id: str
    number: int
    file_name: str
    media_type: str
    size: int
    pages: int | None
    parse_status: ParseStatus
    review_status: ReviewStatus
    quarantine_reasons: list[str]
    warnings: list[str]
    job_id: str | None
    uploaded_by: str
    uploaded_by_name: str | None
    created_at: dt.datetime
    # Send it back as `If-Match` to release or reject (Task 1.6, R1.9).
    revision: str

    @classmethod
    def of(cls, version: VersionRecord, uploader: str | None) -> VersionOut:
        warnings = version.parser.get("warnings", [])
        return cls(
            id=version.id,
            document_id=version.document_id,
            number=version.number,
            file_name=version.file_name,
            media_type=version.media_type,
            size=version.size,
            pages=version.pages,
            parse_status=version.parse_status,
            review_status=version.review_status,
            quarantine_reasons=list(version.quarantine_reasons),
            warnings=[str(w) for w in warnings] if isinstance(warnings, list) else [],
            job_id=version.job_id,
            uploaded_by=version.uploaded_by,
            uploaded_by_name=uploader,
            created_at=version.created_at,
            revision=_revision(version),
        )


class DocumentOut(BaseModel):
    id: str
    title: str
    created_at: dt.datetime
    latest: VersionOut
    versions: int


class UploadOut(BaseModel):
    outcome: UploadOutcome
    document: DocumentOut
    version: VersionOut


class BlockOut(BaseModel):
    position: int
    kind: BlockKind
    text: str
    page: int | None
    path: list[str]
    level: int
    start: int
    end: int
    flags: list[str]

    @classmethod
    def of(cls, block: Block) -> BlockOut:
        return cls(
            position=block.position,
            kind=block.kind,
            text=block.text,
            page=block.page,
            path=list(block.path),
            level=block.level,
            start=block.start,
            end=block.end,
            flags=list(block.flags),
        )


def _revision(version: VersionRecord) -> str:
    return revision_of(version.id, version.parse_status, version.review_status, version.deleted_at)


async def _names(platform: PlatformStore, versions: list[VersionRecord]) -> dict[str, str]:
    names: dict[str, str] = {}
    for user_id in {v.uploaded_by for v in versions}:
        user = await platform.get_user(user_id)
        if user is not None:
            names[user_id] = user.name
    return names


async def _version_out(platform: PlatformStore, version: VersionRecord) -> VersionOut:
    names = await _names(platform, [version])
    return VersionOut.of(version, names.get(version.uploaded_by))


async def _document_out(
    store: DocumentStore, platform: PlatformStore, document: DocumentRecord
) -> DocumentOut | None:
    versions = await store.list_versions(document.tenant_id, document.project_id, document.id)
    if not versions:
        return None
    latest = max(versions, key=lambda v: v.number)
    return DocumentOut(
        id=document.id,
        title=document.title,
        created_at=document.created_at,
        latest=await _version_out(platform, latest),
        versions=len(versions),
    )


# ---- accepted types (P2, R3a.5) -----------------------------------------------------------


@router.get("/documents/accepted-types", dependencies=[Depends(require("view"))])
async def accepted_types(settings: SettingsDep) -> AcceptedTypesOut:
    """What the upload dialog may offer: exactly what the server accepts (S-8)."""
    by_key = {file_type.key: file_type for file_type in ALL_TYPES}
    return AcceptedTypesOut(
        types=[FileTypeOut.of(by_key[key]) for key in settings.upload_accepted_types],
        max_bytes=settings.upload_max_bytes,
    )


# ---- upload (P1, P2, P5) ------------------------------------------------------------------


async def _read_limited(file: UploadFile, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(READ_CHUNK):
        size += len(chunk)
        if size > limit:
            raise PayloadTooLargeError(
                "file_too_large", "This file is too large", {"max_bytes": limit}
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _clean_name(name: str) -> str:
    """The name only: browsers on some systems send the whole path."""
    cleaned = _PATH_PART.sub("", name).strip()[:MAX_FILE_NAME]
    if not cleaned:
        raise InvalidInputError("file_name_missing", "The file has no name")
    return cleaned


def _title(file_name: str, file_type: FileType) -> str:
    lowered = file_name.casefold()
    for extension in file_type.extensions:
        if lowered.endswith(extension):
            return file_name[: -len(extension)] or file_name
    return file_name


@router.post(
    "/projects/{project_id}/documents",
    status_code=201,
    dependencies=[Depends(require("manage_requirements"))],
)
async def upload_document(
    project_id: str,
    ctx: ContextDep,
    settings: SettingsDep,
    store: DocumentStoreDep,
    files: FileStoreDep,
    jobs: JobStoreDep,
    enqueue: EnqueueDep,
    platform: PlatformStoreDep,
    response: Response,
    file: Annotated[UploadFile, File()],
    choice: Annotated[UploadChoice, Form()] = "auto",
    document_id: Annotated[str | None, Form()] = None,
) -> UploadOut:
    """Stores a file and queues its reading. The same content again answers "duplicate"
    (200) with the version already there; otherwise the file becomes a new version (same
    name stem) or a new document. `choice` overrides that guess."""
    data = await _read_limited(file, settings.upload_max_bytes)
    name = _clean_name(file.filename or "")
    checked = check_file(
        name,
        data,
        settings.upload_accepted_types,
        zip_max_unpacked=settings.upload_zip_max_unpacked_bytes,
        zip_max_parts=settings.upload_zip_max_parts,
    )
    if checked.problem is not None or checked.type is None:
        problem = checked.problem or "unsupported_type"
        if problem == "empty_file":
            raise InvalidInputError(problem, "The file is empty")
        if problem in _TOO_LARGE:
            raise PayloadTooLargeError(problem, "This file unpacks to too much data")
        raise UnsupportedMediaError(
            problem,
            "This file type is not accepted, or the file is not what its name says",
            {"accepted": list(settings.upload_accepted_types)},
        )
    file_type = checked.type
    sha256 = hashlib.sha256(data).hexdigest()

    duplicate = await store.find_version_by_sha(ctx.tenant_id, project_id, sha256)
    if duplicate is not None:
        document = await store.get_document(ctx.tenant_id, project_id, duplicate.document_id)
        out = document and await _document_out(store, platform, document)
        if out is not None:
            response.status_code = 200
            log.info("document_upload_duplicate", version_id=duplicate.id)
            return UploadOut(
                outcome="duplicate",
                document=out,
                version=await _version_out(platform, duplicate),
            )

    target = await _target(store, ctx.tenant_id, project_id, name, sha256, choice, document_id)
    outcome: UploadKind = "new_version" if target else "new_document"
    version_id, doc_id = str(new_id()), target or str(new_id())
    extension = name[name.rfind(".") :].casefold() if "." in name else ""
    key = f"projects/{project_id}/documents/{doc_id}/{version_id}-{sha256}{extension}"
    await run_in_threadpool(files.put_once, key, data, file_type.media_type)

    job = await jobs.create(
        tenant_id=ctx.tenant_id,
        project_id=project_id,
        kind="parse",
        created_by=ctx.user_id,
        now=utcnow(),
    )
    version = await store.add_version(
        tenant_id=ctx.tenant_id,
        project_id=project_id,
        version=NewVersion(
            id=version_id,
            document_id=doc_id,
            sha256=sha256,
            file_key=key,
            file_name=name,
            media_type=file_type.media_type,
            size=len(data),
            job_id=job.id,
            uploaded_by=ctx.user_id,
        ),
        new_title=None if target else _title(name, file_type),
        actor_id=ctx.user_id,
        now=utcnow(),
    )
    enqueue(PARSE_TASK_NAME, {"job_id": job.id, "version_id": version.id})
    log.info(
        "document_uploaded",
        version_id=version.id,
        document_id=doc_id,
        outcome=outcome,
        size=len(data),
        type=file_type.key,
    )
    document = await store.get_document(ctx.tenant_id, project_id, doc_id)
    out = document and await _document_out(store, platform, document)
    if out is None:  # deleted by someone else in the meantime
        raise NotFoundError("document_not_found", "No such document")
    return UploadOut(outcome=outcome, document=out, version=await _version_out(platform, version))


async def _target(
    store: DocumentStore,
    tenant_id: str,
    project_id: str,
    name: str,
    sha256: str,
    choice: UploadChoice,
    document_id: str | None,
) -> str | None:
    """The document the upload becomes a version of, or None for a new document."""
    if choice == "new_document":
        return None
    if choice == "new_version":
        if not document_id:
            raise InvalidInputError("document_id_needed", "Name the document to add a version to")
        if await store.get_document(tenant_id, project_id, document_id) is None:
            raise NotFoundError("document_not_found", "No such document")
        return document_id
    kind, target = decide_upload(await store.known_versions(tenant_id, project_id), name, sha256)
    return target if kind == "new_version" else None


# ---- documents and versions ---------------------------------------------------------------


@router.get("/projects/{project_id}/documents", dependencies=[Depends(require("view"))])
async def list_documents(
    project_id: str,
    ctx: ContextDep,
    store: DocumentStoreDep,
    platform: PlatformStoreDep,
    cursor: CursorQuery = None,
    limit: LimitQuery = DEFAULT_LIMIT,
) -> Page[DocumentOut]:
    documents = await store.list_documents(ctx.tenant_id, project_id)
    page, next_cursor = page_of(
        documents, cursor=cursor, limit=limit, key=lambda d: (d.created_at, d.id)
    )
    items = [out for d in page if (out := await _document_out(store, platform, d)) is not None]
    return Page(items=items, next_cursor=next_cursor)


@router.get("/documents/{document_id}/versions", dependencies=[Depends(require("view"))])
async def list_versions(
    document_id: str,
    ctx: ContextDep,
    store: DocumentStoreDep,
    platform: PlatformStoreDep,
    cursor: CursorQuery = None,
    limit: LimitQuery = DEFAULT_LIMIT,
) -> Page[VersionOut]:
    """Oldest first, as every list; the version history shows them newest first."""
    if await store.get_document(ctx.tenant_id, ctx.project_id, document_id) is None:
        raise NotFoundError("document_not_found", "No such document")
    versions = await store.list_versions(ctx.tenant_id, ctx.project_id, document_id)
    page, next_cursor = page_of(
        versions, cursor=cursor, limit=limit, key=lambda v: (v.created_at, v.id)
    )
    names = await _names(platform, page)
    return Page(
        items=[VersionOut.of(v, names.get(v.uploaded_by)) for v in page], next_cursor=next_cursor
    )


async def _version(store: DocumentStore, ctx: ContextDep, version_id: str) -> VersionRecord:
    version = await store.get_version(ctx.tenant_id, ctx.project_id, version_id)
    if version is None:
        raise NotFoundError("version_not_found", "No such document version")
    return version


@router.delete(
    "/document-versions/{version_id}",
    status_code=204,
    dependencies=[Depends(require("manage_requirements"))],
)
async def delete_version(version_id: str, ctx: ContextDep, store: DocumentStoreDep) -> Response:
    """Hides the newest version; its file and row stay for audit (P1)."""
    deleted = await store.delete_version(
        tenant_id=ctx.tenant_id,
        project_id=ctx.project_id,
        version_id=version_id,
        actor_id=ctx.user_id,
        now=utcnow(),
    )
    if deleted is None:
        raise NotFoundError("version_not_found", "No such document version")
    log.info("document_version_deleted", version_id=version_id)
    return Response(status_code=204)


# ---- reading ------------------------------------------------------------------------------


def _encode_position(position: int) -> str:
    return base64.urlsafe_b64encode(f"block:{position}".encode()).decode().rstrip("=")


def _decode_position(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        prefix, _, number = raw.partition(":")
        if prefix != "block":
            raise ValueError(raw)
        return int(number)
    except ValueError, binascii.Error, UnicodeDecodeError:
        raise InvalidInputError("invalid_cursor", "This page link is not valid") from None


@router.get("/document-versions/{version_id}/blocks", dependencies=[Depends(require("view"))])
async def list_blocks(
    version_id: str,
    ctx: ContextDep,
    store: DocumentStoreDep,
    cursor: CursorQuery = None,
    limit: Annotated[int, Query(ge=1, le=MAX_BLOCK_LIMIT)] = DEFAULT_BLOCK_LIMIT,
) -> Page[BlockOut]:
    """The version's blocks in reading order, `limit` at a time."""
    after = _decode_position(cursor) if cursor else -1
    await _version(store, ctx, version_id)
    blocks = await store.list_blocks(
        ctx.tenant_id, ctx.project_id, version_id, after=after, limit=limit + 1
    )
    page = blocks[:limit]
    next_cursor = _encode_position(page[-1].position) if len(blocks) > limit else None
    return Page(items=[BlockOut.of(b) for b in page], next_cursor=next_cursor)


@router.get(
    "/document-versions/{version_id}/file",
    dependencies=[Depends(require("view"))],
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def download_file(
    version_id: str, ctx: ContextDep, store: DocumentStoreDep, files: FileStoreDep
) -> Response:
    """The stored file, always as a download (never shown inside the app's pages)."""
    version = await _version(store, ctx, version_id)
    data = await run_in_threadpool(files.get, version.file_key)
    ascii_name = version.file_name.encode("ascii", "replace").decode().replace('"', "")
    disposition = (
        f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(version.file_name)}"
    )
    return Response(
        content=data,
        media_type=version.media_type,
        headers={"Content-Disposition": disposition, "Cache-Control": "private, no-store"},
    )


# ---- quarantine (P6, R3a.4) ---------------------------------------------------------------


async def _review(
    version_id: str,
    target: ReviewTarget,
    if_match: str | None,
    ctx: ContextDep,
    store: DocumentStore,
    platform: PlatformStore,
) -> VersionOut:
    def fresh(current: VersionRecord) -> None:
        check_revision(if_match, _revision(current))

    version = await store.review_version(
        tenant_id=ctx.tenant_id,
        project_id=ctx.project_id,
        version_id=version_id,
        target=target,
        actor_id=ctx.user_id,
        now=utcnow(),
        check=fresh,
    )
    if version is None:
        raise NotFoundError("version_not_found", "No such document version")
    log.info("document_version_reviewed", version_id=version_id, review_status=target)
    return await _version_out(platform, version)


IfMatch = Annotated[str | None, Header()]


@router.post(
    "/document-versions/{version_id}/release",
    dependencies=[Depends(require("manage_requirements"))],
)
async def release_version(
    version_id: str,
    ctx: ContextDep,
    store: DocumentStoreDep,
    platform: PlatformStoreDep,
    if_match: IfMatch = None,
) -> VersionOut:
    """Lets AI steps read a quarantined version (masked, as every AI call is)."""
    return await _review(version_id, "released", if_match, ctx, store, platform)


@router.post(
    "/document-versions/{version_id}/reject",
    dependencies=[Depends(require("manage_requirements"))],
)
async def reject_version(
    version_id: str,
    ctx: ContextDep,
    store: DocumentStoreDep,
    platform: PlatformStoreDep,
    if_match: IfMatch = None,
) -> VersionOut:
    """Keeps a quarantined version out of every AI step; it stays visible as rejected."""
    return await _review(version_id, "rejected", if_match, ctx, store, platform)
