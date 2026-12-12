"""The parse job on the `documents` queue (Task 3a.3; decision 0016, P5 and P6).

Upload → version `queued` → this job: `parsing`, read the stored file into blocks, run
the text-kept and quarantine checks, save → `parsed`, `requires_review` or `failed`.
Reading runs in a thread with a time limit; Celery's hard limit (a little longer) stops
a worker that is stuck anyway. Docling loads only inside the reader, so every worker can
import this module.
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable

import structlog

from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.jobs.celery_app import PARSE_TASK_NAME, app, run_job, settings
from testoriumz.jobs.models import SqlJobStore
from testoriumz.jobs.runs import JobHandle, JobStatus
from testoriumz.modules.document_understanding.stages.s02_parse.read import (
    ReadOptions,
    ReadResult,
    read_document,
)
from testoriumz.modules.documents.filetypes import type_for_name
from testoriumz.modules.documents.sql import SqlDocumentStore
from testoriumz.modules.documents.store import DocumentStore
from testoriumz.storage.files import FileStore
from testoriumz.storage.s3 import ObjectStore

log = structlog.get_logger(__name__)

# Celery stops the worker process this long after the job's own time limit has passed.
HARD_LIMIT_MARGIN_SECONDS = 120

__all__ = ["PARSE_TASK_NAME", "parse_task", "parse_version"]

ReadDocument = Callable[[str, bytes, ReadOptions], ReadResult]


def _error_code(exc: BaseException) -> str:
    return "time_limit" if isinstance(exc, TimeoutError) else type(exc).__name__


async def parse_version(
    handle: JobHandle,
    *,
    store: DocumentStore,
    files: FileStore,
    version_id: str,
    options: ReadOptions,
    read: ReadDocument = read_document,
) -> None:
    version = await store.get_version_by_id(version_id)
    if version is None:
        raise LookupError("The document version is gone")
    file_type = type_for_name(version.file_name)
    if file_type is None:
        raise ValueError("The file type has no reader")
    await store.set_parse_status(version_id, "parsing")
    await handle.progress(step="reading", blocks=0)
    try:
        data = await asyncio.to_thread(files.get, version.file_key)
        result: ReadResult = await asyncio.wait_for(
            asyncio.to_thread(read, file_type.key, data, options),
            timeout=options.time_limit_seconds,
        )
    except Exception as exc:
        log.warning("parse_failed", version_id=version_id, error=_error_code(exc))
        await store.save_parse_result(
            version_id,
            blocks=[],
            pages=None,
            parser={"error": _error_code(exc), "warnings": []},
            parse_status="failed",
            quarantine_reasons=[],
        )
        raise
    await handle.progress(step="saving", blocks=len(result.blocks))
    await store.save_parse_result(
        version_id,
        blocks=result.blocks,
        pages=result.pages,
        parser=result.parser,
        parse_status=result.parse_status,
        quarantine_reasons=result.quarantine_reasons,
    )
    for warning in result.parser.get("warnings", []):
        await handle.warn(str(warning))
    await handle.progress(step="done", blocks=len(result.blocks), status=result.parse_status)
    log.info(
        "parse_done",
        version_id=version_id,
        blocks=len(result.blocks),
        status=result.parse_status,
        text_kept=result.parser.get("text_kept"),
        quarantined=bool(result.quarantine_reasons),
    )


@app.task(
    name=PARSE_TASK_NAME,
    time_limit=settings.parse_time_limit_seconds + HARD_LIMIT_MARGIN_SECONDS,
)
def parse_task(job_id: str, version_id: str) -> JobStatus | None:
    async def main() -> JobStatus | None:
        engine = make_engine(settings, null_pool=True)
        try:
            sessionmaker = make_sessionmaker(engine)
            fn = functools.partial(
                parse_version,
                store=SqlDocumentStore(sessionmaker),
                files=ObjectStore.from_settings(settings),
                version_id=version_id,
                options=ReadOptions.from_settings(settings),
            )
            return await run_job(
                SqlJobStore(sessionmaker),
                job_id,
                fn,
                heartbeat_every=settings.job_heartbeat_interval_seconds,
            )
        finally:
            await engine.dispose()

    return asyncio.run(main())
