"""Safety: nobody reads another project's or another tenant's data (decision 0004, A9).

V1: projects, members, environments, jobs and runs. V3a: documents. V10 adds labels and
search.
"""

import asyncio
import datetime as dt
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from testoriumz.ids import new_id
from testoriumz.jobs.memory import MemoryJobStore
from testoriumz.modules.documents.memory import MemoryDocumentStore
from testoriumz.modules.documents.store import NewVersion
from testoriumz.platform.memory import MemoryPlatformStore
from testoriumz.platform.store import UserRecord

pytestmark = pytest.mark.safety

SignIn = Callable[..., tuple[TestClient, UserRecord]]
NOW = dt.datetime(2026, 12, 12, tzinfo=dt.UTC)


def _project(admin: TestClient, name: str) -> str:
    response = admin.post(
        "/api/projects",
        json={"name": name, "environment": {"name": "UAT", "base_url": "https://uat.x"}},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _job(job_store: MemoryJobStore, tenant_id: str, project_id: str) -> str:
    snap = asyncio.run(
        job_store.create(
            tenant_id=tenant_id, project_id=project_id, kind="demo", created_by="u", now=NOW
        )
    )
    return snap.id


def test_a_member_of_one_project_reads_nothing_of_another(
    sign_in: SignIn, job_store: MemoryJobStore
) -> None:
    admin, _ = sign_in("admin")
    tester, user = sign_in("tester")
    shop, bank = _project(admin, "Shop"), _project(admin, "Bank")
    added = admin.post(f"/api/projects/{shop}/members", json={"user_id": user.id})
    assert added.status_code == 201
    bank_job = _job(job_store, "default", bank)

    assert [p["id"] for p in tester.get("/api/projects").json()["items"]] == [shop]
    for path in (f"/api/projects/{bank}/members", f"/api/projects/{bank}/environments"):
        refused = tester.get(path)
        assert refused.status_code == 403 and refused.json()["code"] == "not_a_member", path
    run = tester.post(f"/api/projects/{bank}/runs", json={})
    assert run.status_code == 403 and run.json()["code"] == "not_a_member"
    # A job of the other project: refused by its project, and unknown from this one.
    assert tester.get(f"/api/jobs/{bank_job}", headers={"X-Project-Id": bank}).status_code == 403
    from_shop = tester.get(f"/api/jobs/{bank_job}", headers={"X-Project-Id": shop})
    assert from_shop.status_code == 404 and from_shop.json()["code"] == "job_not_found"
    # Naming one project in the path and another in the header is refused too.
    mixed = tester.get(f"/api/projects/{bank}/environments", headers={"X-Project-Id": shop})
    assert mixed.status_code == 403


def test_even_an_admin_reads_nothing_of_another_tenant(
    sign_in: SignIn, platform_store: MemoryPlatformStore, job_store: MemoryJobStore
) -> None:
    admin, owner = sign_in("admin")
    other = asyncio.run(
        platform_store.add_project(
            tenant_id="other-tenant",
            name="Their project",
            description=None,
            base_url=None,
            created_by=owner.id,
            now=NOW,
            environment=("UAT", "https://uat.other"),
        )
    )
    their_job = _job(job_store, "other-tenant", other.id)

    names = [p["name"] for p in admin.get("/api/projects").json()["items"]]
    assert "Their project" not in names
    for path in (f"/api/projects/{other.id}/members", f"/api/projects/{other.id}/environments"):
        missing = admin.get(path)
        assert missing.status_code == 404 and missing.json()["code"] == "project_not_found", path
    put = admin.put(f"/api/projects/{other.id}/privacy-mask", json={"enabled": False})
    assert put.status_code == 404
    kept = asyncio.run(platform_store.get_project("other-tenant", other.id))
    assert kept is not None and kept.privacy_mask is True
    job = admin.get(f"/api/jobs/{their_job}", headers={"X-Project-Id": other.id})
    assert job.status_code == 404


def test_documents_of_another_tenant_are_not_found(
    sign_in: SignIn,
    platform_store: MemoryPlatformStore,
    document_store: MemoryDocumentStore,
) -> None:
    """V3a: documents, versions, blocks and files (decision 0016)."""
    admin, owner = sign_in("admin")
    other = asyncio.run(
        platform_store.add_project(
            tenant_id="other-tenant",
            name="Their project",
            description=None,
            base_url=None,
            created_by=owner.id,
            now=NOW,
            environment=None,
        )
    )
    version = asyncio.run(
        document_store.add_version(
            tenant_id="other-tenant",
            project_id=other.id,
            version=NewVersion(
                id=str(new_id()),
                document_id=str(new_id()),
                sha256="aaa",
                file_key="k",
                file_name="Theirs.pdf",
                media_type="application/pdf",
                size=1,
                job_id=None,
                uploaded_by=owner.id,
            ),
            new_title="Theirs",
            actor_id=owner.id,
            now=NOW,
        )
    )
    header = {"X-Project-Id": other.id}
    assert admin.get(f"/api/projects/{other.id}/documents").status_code == 404
    for path in (
        f"/api/documents/{version.document_id}/versions",
        f"/api/document-versions/{version.id}/blocks",
        f"/api/document-versions/{version.id}/file",
    ):
        assert admin.get(path, headers=header).status_code == 404, path
    deleted = admin.delete(f"/api/document-versions/{version.id}", headers=header)
    assert deleted.status_code == 404
    assert asyncio.run(document_store.get_version("other-tenant", other.id, version.id))
