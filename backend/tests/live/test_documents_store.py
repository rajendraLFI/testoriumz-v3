"""The DocumentStore contract (Task 3a.2). Each test runs against the in-memory store (the
normal suite) and against Postgres (marker `live`), so the fake used by the API tests
behaves like the real one."""

import datetime as dt
from collections.abc import AsyncIterator

import pytest

from testoriumz.config import Settings
from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.errors import ConflictError
from testoriumz.ids import new_id
from testoriumz.modules.document_understanding.stages.s02_parse.blocks import (
    RawItem,
    build_blocks,
)
from testoriumz.modules.documents.memory import MemoryDocumentStore
from testoriumz.modules.documents.sql import SqlDocumentStore
from testoriumz.modules.documents.store import DocumentStore, NewVersion, VersionRecord

NOW = dt.datetime(2026, 12, 12, 9, 0, tzinfo=dt.UTC)
T, P, OTHER = "default", "project-1", "project-2"
MISSING_ID = "01970000-0000-7000-8000-000000000000"


@pytest.fixture(params=["memory", pytest.param("sql", marks=pytest.mark.live)])
def store_kind(request: pytest.FixtureRequest) -> Settings | None:
    if request.param == "memory":
        return None
    request.getfixturevalue("migrated_database")
    settings: Settings = request.getfixturevalue("live_settings")
    return settings


@pytest.fixture
async def store(store_kind: Settings | None) -> AsyncIterator[DocumentStore]:
    if store_kind is None:
        yield MemoryDocumentStore()
        return
    engine = make_engine(store_kind, null_pool=True)
    yield SqlDocumentStore(make_sessionmaker(engine))
    await engine.dispose()


async def _add(
    store: DocumentStore,
    name: str,
    sha: str,
    *,
    document_id: str | None = None,
    project: str = P,
    minutes: int = 0,
) -> VersionRecord:
    version = NewVersion(
        id=str(new_id()),
        document_id=document_id or str(new_id()),
        sha256=sha,
        file_key=f"projects/{project}/documents/x/{sha}.pdf",
        file_name=name,
        media_type="application/pdf",
        size=10,
        job_id=str(new_id()),
        uploaded_by="u1",
    )
    return await store.add_version(
        tenant_id=T,
        project_id=project,
        version=version,
        new_title=None if document_id else name.removesuffix(".pdf"),
        actor_id="u1",
        now=NOW + dt.timedelta(minutes=minutes),
    )


async def test_documents_and_versions(store: DocumentStore) -> None:
    v1 = await _add(store, "Shop v1.pdf", "aaa")
    v2 = await _add(store, "Shop v2.pdf", "bbb", document_id=v1.document_id, minutes=1)
    other = await _add(store, "Bank.pdf", "ccc", project=OTHER)

    assert (v1.number, v2.number) == (1, 2)
    assert (v1.parse_status, v1.review_status, v1.quarantine_reasons) == ("queued", "clear", ())
    [document] = await store.list_documents(T, P)
    assert (document.id, document.title, document.title_stem) == (v1.document_id, "Shop v1", "shop")
    assert [v.id for v in await store.list_versions(T, P, v1.document_id)] == [v1.id, v2.id]
    known = await store.known_versions(T, P)
    assert {(k.title, k.number, k.sha256) for k in known} == {
        ("Shop v1.pdf", 1, "aaa"),
        ("Shop v2.pdf", 2, "bbb"),
    }
    found = await store.find_version_by_sha(T, P, "bbb")
    assert found is not None and found.id == v2.id
    assert await store.find_version_by_sha(T, P, "ccc") is None  # another project
    assert await store.get_version(T, P, other.id) is None
    assert await store.get_version(T, OTHER, other.id) is not None
    assert await store.get_document(T, OTHER, v1.document_id) is None
    assert await store.get_version(T, P, "not-a-uuid") is None
    assert await store.list_versions(T, P, MISSING_ID) == []


async def test_a_version_of_a_missing_document_is_refused(store: DocumentStore) -> None:
    with pytest.raises(LookupError):
        await _add(store, "Shop.pdf", "aaa", document_id=MISSING_ID)


async def test_only_the_newest_is_deleted_and_numbers_go_on(store: DocumentStore) -> None:
    v1 = await _add(store, "Shop v1.pdf", "aaa")
    v2 = await _add(store, "Shop v2.pdf", "bbb", document_id=v1.document_id, minutes=1)

    with pytest.raises(ConflictError) as refused:
        await store.delete_version(
            tenant_id=T, project_id=P, version_id=v1.id, actor_id="u1", now=NOW
        )
    assert refused.value.code == "not_newest"
    deleted = await store.delete_version(
        tenant_id=T, project_id=P, version_id=v2.id, actor_id="u1", now=NOW
    )
    assert deleted is not None and deleted.deleted_at == NOW
    assert await store.get_version(T, P, v2.id) is None
    assert await store.find_version_by_sha(T, P, "bbb") is None
    assert [k.sha256 for k in await store.known_versions(T, P)] == ["aaa"]

    v3 = await _add(store, "Shop v2.pdf", "bbb", document_id=v1.document_id, minutes=2)
    assert v3.number == 3
    assert (
        await store.delete_version(
            tenant_id=T, project_id=OTHER, version_id=v3.id, actor_id="u1", now=NOW
        )
        is None
    )

    for version in (v3, v1):
        await store.delete_version(
            tenant_id=T, project_id=P, version_id=version.id, actor_id="u1", now=NOW
        )
    assert await store.list_documents(T, P) == []


async def test_parse_results_blocks_and_quarantine(store: DocumentStore) -> None:
    version = await _add(store, "Shop.pdf", "aaa")
    await store.set_parse_status(version.id, "parsing")
    loaded = await store.get_version_by_id(version.id)
    assert loaded is not None and loaded.parse_status == "parsing"

    blocks, _ = build_blocks(
        [
            RawItem("heading", "1 Login", 1, level=1),
            RawItem("paragraph", "Users sign in.", 1, flags=("ocr",)),
            RawItem("paragraph", "api_key: abc123xyz789", 2),
        ]
    )
    saved = await store.save_parse_result(
        version.id,
        blocks=blocks,
        pages=2,
        parser={"name": "docling", "warnings": []},
        parse_status="parsed",
        quarantine_reasons=["secret:1"],
    )
    assert saved is not None
    assert (saved.parse_status, saved.pages, saved.review_status) == ("parsed", 2, "quarantined")
    assert saved.quarantine_reasons == ("secret:1",)
    assert saved.parser == {"name": "docling", "warnings": []}

    read = await store.list_blocks(T, P, version.id, after=-1, limit=10)
    assert read == blocks
    assert [b.position for b in await store.list_blocks(T, P, version.id, after=0, limit=1)] == [1]
    assert await store.list_blocks(T, OTHER, version.id, after=-1, limit=10) == []

    # Parsing again replaces the blocks; no secret now → clear.
    fewer, _ = build_blocks([RawItem("paragraph", "Only this.", 1)])
    again = await store.save_parse_result(
        version.id, blocks=fewer, pages=1, parser={}, parse_status="parsed", quarantine_reasons=[]
    )
    assert again is not None and again.review_status == "clear"
    assert await store.list_blocks(T, P, version.id, after=-1, limit=10) == fewer
    assert await store.get_version_by_id(MISSING_ID) is None


async def test_release_and_reject(store: DocumentStore) -> None:
    one = await _add(store, "One.pdf", "aaa")
    two = await _add(store, "Two.pdf", "bbb")
    for version in (one, two):
        await store.save_parse_result(
            version.id,
            blocks=[],
            pages=1,
            parser={},
            parse_status="parsed",
            quarantine_reasons=["secret:1"],
        )

    def refuse(current: VersionRecord) -> None:
        raise ConflictError("version_changed", "stale")

    with pytest.raises(ConflictError):
        await store.review_version(
            tenant_id=T,
            project_id=P,
            version_id=one.id,
            target="released",
            actor_id="u1",
            now=NOW,
            check=refuse,
        )
    still = await store.get_version(T, P, one.id)
    assert still is not None and still.review_status == "quarantined"

    released = await store.review_version(
        tenant_id=T, project_id=P, version_id=one.id, target="released", actor_id="u1", now=NOW
    )
    assert released is not None and released.review_status == "released"
    with pytest.raises(ConflictError) as again:
        await store.review_version(
            tenant_id=T, project_id=P, version_id=one.id, target="rejected", actor_id="u1", now=NOW
        )
    assert again.value.code == "not_quarantined"
    rejected = await store.review_version(
        tenant_id=T, project_id=P, version_id=two.id, target="rejected", actor_id="u1", now=NOW
    )
    assert rejected is not None and rejected.review_status == "rejected"
    assert (
        await store.review_version(
            tenant_id=T,
            project_id=OTHER,
            version_id=two.id,
            target="released",
            actor_id="u1",
            now=NOW,
        )
        is None
    )
