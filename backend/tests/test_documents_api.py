"""Upload, versions, reading and quarantine over HTTP (Task 3a.2; decision 0016).

The app runs with in-memory stores and files (`conftest.py`); the parse worker is not
run here: `_parsed` stands in for it through the store, as Task 3a.3's worker will.
"""

import asyncio
import io
import zipfile
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from testoriumz.config import Settings
from testoriumz.jobs.memory import MemoryJobStore
from testoriumz.modules.document_understanding.stages.s02_parse.blocks import (
    RawItem,
    build_blocks,
)
from testoriumz.modules.documents.memory import MemoryDocumentStore
from testoriumz.platform.store import UserRecord
from testoriumz.storage.memory import MemoryFiles

SignIn = Callable[..., tuple[TestClient, UserRecord]]
Enqueued = list[tuple[str, dict[str, object]]]
PDF = b"%PDF-1.7\nfirst version"
PDF_2 = b"%PDF-1.7\nsecond version"


def code(response: httpx.Response) -> str:
    return str(response.json()["code"])


def _docx(text: bytes = b"<w/>") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", b"<x/>")
        archive.writestr("word/document.xml", text)
    return buffer.getvalue()


@pytest.fixture
def team(sign_in: SignIn) -> dict[str, Any]:
    """A project with a BA, a tester and a viewer as members; the admin made it."""
    admin, _ = sign_in("admin")
    created = admin.post(
        "/api/projects",
        json={"name": "Shop", "environment": {"name": "UAT", "base_url": "https://uat.x"}},
    )
    project = str(created.json()["id"])
    people: dict[str, Any] = {"admin": admin, "project": project}
    for role in ("BA", "tester", "user"):
        signed_in, user = sign_in(role)
        added = admin.post(f"/api/projects/{project}/members", json={"user_id": user.id})
        assert added.status_code == 201
        signed_in.headers["X-Project-Id"] = project
        people[role] = signed_in
        people[f"{role}_user"] = user
    admin.headers["X-Project-Id"] = project
    return people


def _upload(
    client: TestClient,
    project: str,
    name: str,
    data: bytes,
    *,
    headers: dict[str, str] | None = None,
    **form: str,
) -> httpx.Response:
    return client.post(
        f"/api/projects/{project}/documents",
        files={"file": (name, data, "application/octet-stream")},
        data=form,
        headers=headers,
    )


def _parsed(
    store: MemoryDocumentStore, version_id: str, texts: list[str], reasons: list[str] | None = None
) -> None:
    """What the parse worker (Task 3a.3) does at the end: blocks, status and quarantine."""
    blocks, _ = build_blocks([RawItem("paragraph", t, 1) for t in texts])
    saved = asyncio.run(
        store.save_parse_result(
            version_id,
            blocks=blocks,
            pages=1,
            parser={"name": "test", "warnings": ["parser_text_lost"]},
            parse_status="parsed",
            quarantine_reasons=reasons or [],
        )
    )
    assert saved is not None


# ---- accepted types (P2, R3a.5) ------------------------------------------------------


def test_accepted_types_come_from_the_settings(team: dict[str, Any], settings: Settings) -> None:
    viewer = team["user"]
    body = viewer.get("/api/documents/accepted-types").json()
    assert [t["key"] for t in body["types"]] == ["pdf", "docx", "xlsx", "csv", "md", "txt"]
    assert body["types"][0] == {
        "key": "pdf",
        "label": "PDF document",
        "extensions": [".pdf"],
        "media_type": "application/pdf",
    }
    assert body["max_bytes"] == 50 * 1024 * 1024

    settings.upload_accepted_types = ("pdf", "docx")
    narrowed = viewer.get("/api/documents/accepted-types").json()
    assert [t["key"] for t in narrowed["types"]] == ["pdf", "docx"]
    refused = _upload(team["BA"], team["project"], "notes.txt", b"hello")
    assert refused.status_code == 415 and code(refused) == "unsupported_type"
    assert refused.json()["details"]["accepted"] == ["pdf", "docx"]


def test_settings_refuse_an_unknown_type() -> None:
    with pytest.raises(ValidationError, match="doc"):
        Settings(_env_file=None, env="test", upload_accepted_types=("pdf", "doc"))


# ---- upload decisions (P1, R3a.1) ----------------------------------------------------


def test_a_new_file_is_stored_queued_and_audited(
    team: dict[str, Any],
    object_store: MemoryFiles,
    job_store: MemoryJobStore,
    enqueued: Enqueued,
    document_store: MemoryDocumentStore,
) -> None:
    project = team["project"]
    response = _upload(team["BA"], project, "Checkout_BRD_v4.1.pdf", PDF)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["outcome"] == "new_document"
    document, version = body["document"], body["version"]
    assert document["title"] == "Checkout_BRD_v4.1"
    assert (version["number"], version["file_name"], version["size"]) == (
        1,
        "Checkout_BRD_v4.1.pdf",
        len(PDF),
    )
    assert (version["parse_status"], version["review_status"]) == ("queued", "clear")
    assert version["media_type"] == "application/pdf"
    assert version["uploaded_by_name"] == team["BA_user"].name

    [key] = object_store.files
    assert key.startswith(f"projects/{project}/documents/{document['id']}/{version['id']}-")
    assert key.endswith(".pdf") and object_store.files[key] == (PDF, "application/pdf")
    job = job_store.jobs[version["job_id"]]
    assert (job.kind, job.project_id, job.status) == ("parse", project, "queued")
    assert enqueued == [
        ("documents.parse", {"job_id": version["job_id"], "version_id": version["id"]})
    ]
    [audit] = document_store.audit
    assert (audit["action"], audit["item_id"], audit["actor_id"]) == (
        "document_version.uploaded",
        version["id"],
        team["BA_user"].id,
    )


def test_the_same_file_again_is_already_uploaded(
    team: dict[str, Any], object_store: MemoryFiles, enqueued: Enqueued
) -> None:
    first = _upload(team["BA"], team["project"], "Checkout.pdf", PDF).json()
    again = _upload(team["admin"], team["project"], "Something else.pdf", PDF)
    assert again.status_code == 200
    body = again.json()
    assert body["outcome"] == "duplicate"
    assert body["version"]["id"] == first["version"]["id"]
    assert len(object_store.files) == 1 and len(enqueued) == 1


def test_the_same_stem_makes_a_new_version(team: dict[str, Any]) -> None:
    ba, project = team["BA"], team["project"]
    first = _upload(ba, project, "Checkout_BRD_v4.1.pdf", PDF).json()
    second = _upload(ba, project, "Checkout_BRD_v4.2.pdf", PDF_2)
    assert second.status_code == 201
    body = second.json()
    assert body["outcome"] == "new_version"
    assert body["document"]["id"] == first["document"]["id"]
    assert body["version"]["number"] == 2

    listed = ba.get(f"/api/projects/{project}/documents").json()["items"]
    assert len(listed) == 1
    assert (listed[0]["versions"], listed[0]["latest"]["number"]) == (2, 2)
    history = ba.get(f"/api/documents/{first['document']['id']}/versions").json()["items"]
    assert [v["file_name"] for v in history] == ["Checkout_BRD_v4.1.pdf", "Checkout_BRD_v4.2.pdf"]


def test_the_person_can_override_the_choice(team: dict[str, Any]) -> None:
    ba, project = team["BA"], team["project"]
    first = _upload(ba, project, "Checkout_BRD_v4.1.pdf", PDF).json()
    separate = _upload(ba, project, "Checkout_BRD_v4.2.pdf", PDF_2, choice="new_document")
    assert separate.json()["outcome"] == "new_document"
    assert separate.json()["document"]["id"] != first["document"]["id"]

    joined = _upload(
        ba,
        project,
        "Refunds.docx",
        _docx(),
        choice="new_version",
        document_id=first["document"]["id"],
    )
    assert joined.status_code == 201
    assert joined.json()["outcome"] == "new_version"
    assert joined.json()["version"]["number"] == 2

    missing_id = _upload(ba, project, "Other.pdf", b"%PDF-1.7 other", choice="new_version")
    assert missing_id.status_code == 422 and code(missing_id) == "document_id_needed"
    unknown = _upload(
        ba, project, "Other.pdf", b"%PDF-1.7 other", choice="new_version", document_id="nope"
    )
    assert unknown.status_code == 404 and code(unknown) == "document_not_found"


@pytest.mark.parametrize(
    ("name", "data", "status", "problem"),
    [
        ("setup.exe", b"MZ program", 415, "unsupported_type"),
        ("old.xls", b"\xd0\xcf\x11\xe0", 415, "unsupported_type"),
        ("fake.pdf", b"MZ program", 415, "type_mismatch"),
        ("empty.pdf", b"", 422, "empty_file"),
    ],
)
def test_wrong_files_are_refused_and_nothing_is_stored(
    team: dict[str, Any],
    object_store: MemoryFiles,
    name: str,
    data: bytes,
    status: int,
    problem: str,
) -> None:
    refused = _upload(team["BA"], team["project"], name, data)
    assert refused.status_code == status and code(refused) == problem
    assert object_store.files == {}


def test_size_limits(team: dict[str, Any], settings: Settings) -> None:
    settings.upload_max_bytes = 100
    too_big = _upload(team["BA"], team["project"], "big.pdf", b"%PDF-1.7" + b"x" * 100)
    assert too_big.status_code == 413 and code(too_big) == "file_too_large"

    settings.upload_max_bytes = 10_000_000
    settings.upload_zip_max_unpacked_bytes = 1_000
    bomb = _upload(team["BA"], team["project"], "bomb.docx", _docx(b"0" * 5_000))
    assert bomb.status_code == 413 and code(bomb) == "zip_too_large"


def test_a_path_in_the_file_name_is_dropped(team: dict[str, Any]) -> None:
    sent = _upload(team["BA"], team["project"], "C:\\Users\\ann\\..\\Shop.pdf", PDF)
    assert sent.json()["version"]["file_name"] == "Shop.pdf"


# ---- capabilities --------------------------------------------------------------------


def test_only_manage_requirements_uploads_and_everyone_reads(team: dict[str, Any]) -> None:
    project = team["project"]
    for role in ("tester", "user"):
        refused = _upload(team[role], project, "Shop.pdf", PDF)
        assert refused.status_code == 403 and code(refused) == "missing_capability", role
    uploaded = _upload(team["BA"], project, "Shop.pdf", PDF).json()
    version_id = uploaded["version"]["id"]
    for role in ("tester", "user"):
        client = team[role]
        assert client.get(f"/api/projects/{project}/documents").status_code == 200
        assert client.get(f"/api/document-versions/{version_id}/blocks").status_code == 200
        assert client.get(f"/api/document-versions/{version_id}/file").status_code == 200
        deleted = client.delete(f"/api/document-versions/{version_id}")
        assert deleted.status_code == 403, role


# ---- delete (P1) ---------------------------------------------------------------------


def test_only_the_newest_version_can_be_deleted_and_the_file_stays(
    team: dict[str, Any], object_store: MemoryFiles, document_store: MemoryDocumentStore
) -> None:
    ba, project = team["BA"], team["project"]
    first = _upload(ba, project, "Shop v1.pdf", PDF).json()
    second = _upload(ba, project, "Shop v2.pdf", PDF_2).json()
    v1, v2 = first["version"]["id"], second["version"]["id"]

    older = ba.delete(f"/api/document-versions/{v1}")
    assert older.status_code == 409 and code(older) == "not_newest"
    assert ba.delete(f"/api/document-versions/{v2}").status_code == 204
    history = ba.get(f"/api/documents/{first['document']['id']}/versions").json()["items"]
    assert [v["id"] for v in history] == [v1]
    assert ba.get(f"/api/document-versions/{v2}/blocks").status_code == 404
    assert len(object_store.files) == 2  # kept for audit
    assert document_store.audit[-1]["action"] == "document_version.deleted"

    # The same file again counts as new once its version is deleted; numbers go on.
    again = _upload(ba, project, "Shop v2.pdf", PDF_2).json()
    assert (again["outcome"], again["version"]["number"]) == ("new_version", 3)

    assert ba.delete(f"/api/document-versions/{again['version']['id']}").status_code == 204
    assert ba.delete(f"/api/document-versions/{v1}").status_code == 204
    assert ba.get(f"/api/projects/{project}/documents").json()["items"] == []


# ---- reading (R3a.2) -----------------------------------------------------------------


def test_blocks_are_read_in_pages(
    team: dict[str, Any], document_store: MemoryDocumentStore
) -> None:
    uploaded = _upload(team["BA"], team["project"], "Shop.pdf", PDF).json()
    version_id = uploaded["version"]["id"]
    _parsed(document_store, version_id, ["One", "Two", "Three"])
    reader = team["tester"]

    first = reader.get(f"/api/document-versions/{version_id}/blocks", params={"limit": 2}).json()
    assert [b["text"] for b in first["items"]] == ["One", "Two"]
    assert first["items"][1] == {
        "position": 1,
        "kind": "paragraph",
        "text": "Two",
        "page": 1,
        "path": [],
        "level": 0,
        "start": 5,
        "end": 8,
        "flags": [],
    }
    rest = reader.get(
        f"/api/document-versions/{version_id}/blocks",
        params={"limit": 2, "cursor": first["next_cursor"]},
    ).json()
    assert [b["text"] for b in rest["items"]] == ["Three"] and rest["next_cursor"] is None
    bad = reader.get(f"/api/document-versions/{version_id}/blocks", params={"cursor": "x"})
    assert bad.status_code == 422 and code(bad) == "invalid_cursor"

    version = reader.get(f"/api/documents/{uploaded['document']['id']}/versions").json()
    assert version["items"][0]["parse_status"] == "parsed"
    assert version["items"][0]["pages"] == 1
    assert version["items"][0]["warnings"] == ["parser_text_lost"]


def test_the_file_downloads_with_its_name(team: dict[str, Any]) -> None:
    uploaded = _upload(team["BA"], team["project"], "Shop BRD é.pdf", PDF).json()
    response = team["user"].get(f"/api/document-versions/{uploaded['version']['id']}/file")
    assert response.status_code == 200 and response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment;") and "Shop%20BRD%20%C3%A9.pdf" in disposition


# ---- quarantine (P6, R3a.4) ----------------------------------------------------------


def test_a_quarantined_version_is_released_or_rejected_by_a_ba(
    team: dict[str, Any], document_store: MemoryDocumentStore
) -> None:
    ba, project = team["BA"], team["project"]
    one = _upload(ba, project, "Keys.txt", b"api_key: abc123xyz789").json()["version"]["id"]
    two = _upload(ba, project, "Other.txt", b"password: hunter22x").json()["version"]["id"]
    _parsed(document_store, one, ["api_key: abc123xyz789"], reasons=["secret:1"])
    _parsed(document_store, two, ["password: hunter22x"], reasons=["secret:1"])

    versions = {v["id"]: v for v in _all_versions(ba, project)}
    assert versions[one]["review_status"] == "quarantined"
    assert versions[one]["quarantine_reasons"] == ["secret:1"]
    revision = versions[one]["revision"]

    refused = team["tester"].post(
        f"/api/document-versions/{one}/release", headers={"If-Match": revision}
    )
    assert refused.status_code == 403
    stale = ba.post(f"/api/document-versions/{one}/release")
    assert stale.status_code == 409 and code(stale) == "version_changed"
    released = ba.post(f"/api/document-versions/{one}/release", headers={"If-Match": revision})
    assert released.status_code == 200 and released.json()["review_status"] == "released"
    again = ba.post(
        f"/api/document-versions/{one}/release", headers={"If-Match": released.json()["revision"]}
    )
    assert again.status_code == 409 and code(again) == "not_quarantined"

    rejected = ba.post(
        f"/api/document-versions/{two}/reject", headers={"If-Match": versions[two]["revision"]}
    )
    assert rejected.json()["review_status"] == "rejected"
    actions = [a["action"] for a in document_store.audit]
    assert actions[-2:] == ["document_version.released", "document_version.rejected"]


def _all_versions(client: TestClient, project: str) -> list[dict[str, Any]]:
    documents = client.get(f"/api/projects/{project}/documents").json()["items"]
    return [
        v
        for d in documents
        for v in client.get(f"/api/documents/{d['id']}/versions").json()["items"]
    ]


# ---- scope ---------------------------------------------------------------------------


def test_another_projects_versions_are_not_found(team: dict[str, Any]) -> None:
    admin, ba = team["admin"], team["BA"]
    other = admin.post(
        "/api/projects",
        json={"name": "Bank", "environment": {"name": "UAT", "base_url": "https://b.x"}},
    ).json()["id"]
    theirs = _upload(admin, other, "Bank.pdf", PDF, headers={"X-Project-Id": other}).json()
    version_id, document_id = theirs["version"]["id"], theirs["document"]["id"]

    for path in (
        f"/api/document-versions/{version_id}/blocks",
        f"/api/document-versions/{version_id}/file",
        f"/api/documents/{document_id}/versions",
    ):
        missing = admin.get(path)  # the admin's header names the Shop project
        assert missing.status_code == 404, path
    assert admin.delete(f"/api/document-versions/{version_id}").status_code == 404
    # Without a project header nothing is found either.
    del ba.headers["X-Project-Id"]
    assert ba.get(f"/api/document-versions/{version_id}/blocks").status_code == 404
    # The same content in another project is not a duplicate there.
    mine = _upload(ba, team["project"], "Bank.pdf", PDF)
    assert mine.json()["outcome"] == "new_document"
