"""The parse job (Task 3a.3; decision 0016, P5 and P6), with in-memory stores and a fake
reader: status moves, blocks are saved, a secret means quarantine, and a failure or a
time-out leaves the version `failed` and the job failed."""

import datetime as dt
import functools
import time

from testoriumz.config import Settings
from testoriumz.ids import new_id
from testoriumz.jobs.celery_app import run_job
from testoriumz.jobs.memory import MemoryJobStore
from testoriumz.jobs.parse_worker import parse_version
from testoriumz.modules.document_understanding.stages.s02_parse.read import (
    ReadOptions,
    ReadResult,
    read_document,
)
from testoriumz.modules.documents.memory import MemoryDocumentStore
from testoriumz.modules.documents.store import NewVersion, VersionRecord
from testoriumz.storage.memory import MemoryFiles

NOW = dt.datetime(2026, 12, 12, tzinfo=dt.UTC)
OPTIONS = ReadOptions.from_settings(Settings(_env_file=None, env="test"))


Setup = tuple[MemoryJobStore, MemoryDocumentStore, MemoryFiles, VersionRecord, str]


async def _setup(name: str, data: bytes) -> Setup:
    jobs, store, files = MemoryJobStore(), MemoryDocumentStore(), MemoryFiles()
    job = await jobs.create(tenant_id="t", project_id="p", kind="parse", created_by="u", now=NOW)
    files.put_once("k", data)
    version = await store.add_version(
        tenant_id="t",
        project_id="p",
        version=NewVersion(
            id=str(new_id()),
            document_id=str(new_id()),
            sha256="aaa",
            file_key="k",
            file_name=name,
            media_type="text/plain",
            size=len(data),
            job_id=job.id,
            uploaded_by="u",
        ),
        new_title=name,
        actor_id="u",
        now=NOW,
    )
    return jobs, store, files, version, job.id


async def _run(name: str, data: bytes, options: ReadOptions = OPTIONS, read=read_document):  # type: ignore[no-untyped-def]
    jobs, store, files, version, job_id = await _setup(name, data)
    fn = functools.partial(
        parse_version, store=store, files=files, version_id=version.id, options=options, read=read
    )
    status = await run_job(jobs, job_id, fn, heartbeat_every=60)
    return status, jobs, store, version.id, job_id


async def test_a_text_file_is_parsed_and_its_blocks_saved() -> None:
    status, jobs, store, version_id, job_id = await _run(
        "Shop.txt", b"Login\n=====\n\nUsers sign in.\n"
    )
    assert status == "succeeded"
    version = await store.get_version_by_id(version_id)
    assert version is not None
    assert (version.parse_status, version.review_status) == ("parsed", "clear")
    assert [b.text for b in store.blocks[version_id]] == ["Login", "Users sign in."]
    steps = [p["step"] for p in jobs.progress_log[job_id]]
    assert steps == ["reading", "saving", "done"]
    assert jobs.progress_log[job_id][-1] == {"step": "done", "blocks": 2, "status": "parsed"}


async def test_a_secret_puts_the_version_in_quarantine_and_warnings_reach_the_job() -> None:
    status, _, store, version_id, _ = await _run("Keys.txt", b"api_key: abc123xyz789\n")
    version = await store.get_version_by_id(version_id)
    assert status == "succeeded" and version is not None
    assert (version.review_status, version.quarantine_reasons) == ("quarantined", ("secret:1",))


async def test_a_reader_failure_fails_the_version_and_the_job() -> None:
    def broken(type_key: str, data: bytes, options: ReadOptions) -> ReadResult:
        raise RuntimeError("cannot read")

    status, jobs, store, version_id, job_id = await _run("Shop.txt", b"text", read=broken)
    version = await store.get_version_by_id(version_id)
    assert status == "failed" and version is not None
    assert version.parse_status == "failed"
    assert version.parser["error"] == "RuntimeError"
    assert jobs.jobs[job_id].error == "RuntimeError: cannot read"


async def test_a_reader_that_takes_too_long_is_stopped() -> None:
    def slow(type_key: str, data: bytes, options: ReadOptions) -> ReadResult:
        time.sleep(2)
        raise AssertionError("not reached")

    quick = ReadOptions(**{**OPTIONS.__dict__, "time_limit_seconds": 0.1})
    status, _, store, version_id, _ = await _run("Shop.txt", b"text", quick, read=slow)
    version = await store.get_version_by_id(version_id)
    assert status == "failed" and version is not None
    assert (version.parse_status, version.parser["error"]) == ("failed", "time_limit")


async def test_a_missing_version_fails_the_job() -> None:
    jobs = MemoryJobStore()
    job = await jobs.create(tenant_id="t", project_id="p", kind="parse", created_by="u", now=NOW)
    fn = functools.partial(
        parse_version,
        store=MemoryDocumentStore(),
        files=MemoryFiles(),
        version_id=str(new_id()),
        options=OPTIONS,
    )
    assert await run_job(jobs, job.id, fn, heartbeat_every=60) == "failed"


def test_the_parse_task_is_known_to_every_worker() -> None:
    from testoriumz.jobs.celery_app import PARSE_TASK_NAME, TASK_MODULES, app

    assert "testoriumz.jobs.parse_worker" in TASK_MODULES
    app.loader.import_default_modules()
    task = app.tasks[PARSE_TASK_NAME]
    assert task.time_limit == Settings().parse_time_limit_seconds + 120
