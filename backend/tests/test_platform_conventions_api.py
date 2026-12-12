"""API conventions over HTTP (Task 1.6): idempotency keys (R1.8), revisions (R1.9),
problem details and correlation ids (R1.10), cursor paging (R1.11)."""

import asyncio
import datetime as dt
from collections.abc import Callable

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from structlog.testing import capture_logs

from testoriumz.platform.idempotency import body_hash
from testoriumz.platform.memory import MemoryPlatformStore
from testoriumz.platform.store import UserRecord

SignIn = Callable[..., tuple[TestClient, UserRecord]]
AddUser = Callable[..., UserRecord]


def _project(admin: TestClient) -> str:
    response = admin.post("/api/projects", json={"name": "Shop"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _env(admin: TestClient, project_id: str, name: str, key: str | None = None) -> httpx.Response:
    headers = {"Idempotency-Key": key} if key else {}
    return admin.post(
        f"/api/projects/{project_id}/environments",
        json={"name": name, "base_url": "https://uat.example.com"},
        headers=headers,
    )


def _revision(admin: TestClient, user_id: str) -> str:
    users = admin.get("/api/admin/users", params={"limit": 200}).json()["items"]
    return str(next(u["revision"] for u in users if u["id"] == user_id))


# ---- idempotency keys (R1.8) -------------------------------------------------------


def test_the_same_write_twice_with_one_key_makes_one_item(
    sign_in: SignIn, platform_store: MemoryPlatformStore
) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    first = _env(admin, shop, "UAT", key="k-1")
    second = _env(admin, shop, "UAT", key="k-1")
    assert first.status_code == second.status_code == 201
    assert second.json() == first.json()
    assert second.headers["idempotent-replayed"] == "true"
    assert "idempotent-replayed" not in first.headers
    assert len(platform_store.environments) == 1


def test_the_same_key_with_a_different_body_or_route_is_refused(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    assert _env(admin, shop, "UAT", key="k-1").status_code == 201
    other_body = _env(admin, shop, "Production", key="k-1")
    assert other_body.status_code == 422
    assert other_body.json()["code"] == "idempotency_key_reused"
    other_route = admin.post(
        "/api/projects", json={"name": "Shop"}, headers={"Idempotency-Key": "k-1"}
    )
    assert other_route.status_code == 422


def test_a_request_still_running_with_the_key_answers_409(
    sign_in: SignIn, platform_store: MemoryPlatformStore
) -> None:
    admin, user = sign_in("admin")
    shop = _project(admin)
    request_body = b'{"name":"UAT","base_url":"https://uat.example.com"}'
    claimed = asyncio.run(
        platform_store.claim_idempotency_key(
            user_id=user.id,
            key="k-1",
            method="POST",
            path=f"/api/projects/{shop}/environments",
            body_hash=body_hash(request_body),
            now=dt.datetime.now(dt.UTC),
        )
    )
    assert claimed is None  # this test now holds the key, like a first click still running
    response = admin.post(
        f"/api/projects/{shop}/environments",
        content=request_body,
        headers={"Idempotency-Key": "k-1", "content-type": "application/json"},
    )
    assert response.status_code == 409 and response.json()["code"] == "request_in_progress"
    assert platform_store.environments == {}


def test_a_failed_request_frees_its_key(
    app: FastAPI, sign_in: SignIn, platform_store: MemoryPlatformStore
) -> None:
    calls = []

    async def flaky() -> dict[str, str]:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database down")
        return {"ok": "yes"}

    app.add_api_route("/api/test/flaky", flaky, methods=["POST"])
    admin, _ = sign_in("admin")
    headers = {"Idempotency-Key": "k-1"}
    assert admin.post("/api/test/flaky", json={}, headers=headers).status_code == 500
    assert platform_store.idempotency_keys == {}
    retried = admin.post("/api/test/flaky", json={}, headers=headers)
    assert retried.status_code == 200 and retried.json() == {"ok": "yes"}
    assert len(calls) == 2


def test_keys_belong_to_one_user(sign_in: SignIn, platform_store: MemoryPlatformStore) -> None:
    admin, _ = sign_in("admin")
    other_admin, _ = sign_in("admin")
    assert (
        admin.post(
            "/api/projects", json={"name": "A"}, headers={"Idempotency-Key": "k"}
        ).status_code
        == 201
    )
    second = other_admin.post("/api/projects", json={"name": "A"}, headers={"Idempotency-Key": "k"})
    assert second.status_code == 201 and "idempotent-replayed" not in second.headers
    assert len(platform_store.projects) == 2


def test_a_key_must_be_short_and_a_session_is_still_needed(
    sign_in: SignIn, client: TestClient
) -> None:
    admin, _ = sign_in("admin")
    long_key = admin.post(
        "/api/projects", json={"name": "A"}, headers={"Idempotency-Key": "k" * 201}
    )
    assert long_key.status_code == 422 and long_key.json()["code"] == "invalid_idempotency_key"
    anonymous = client.post("/api/projects", json={"name": "A"}, headers={"Idempotency-Key": "k"})
    assert anonymous.status_code == 401


# ---- revisions (R1.9) --------------------------------------------------------------


def test_approval_needs_the_current_revision(sign_in: SignIn, add_user: AddUser) -> None:
    admin, _ = sign_in("admin")
    pending = add_user("new@example.com", status="pending", role="user")
    url = f"/api/admin/users/{pending.id}/approve"
    missing = admin.post(url, json={"role": "tester"})
    assert missing.status_code == 409 and missing.json()["code"] == "version_changed"
    revision = _revision(admin, pending.id)
    done = admin.post(url, json={"role": "tester"}, headers={"If-Match": f'"{revision}"'})
    assert done.status_code == 200
    assert done.json()["revision"] != revision


@pytest.mark.safety
def test_stale_revision_approval_is_refused_and_changes_nothing(
    sign_in: SignIn, add_user: AddUser, platform_store: MemoryPlatformStore
) -> None:
    """Two admins open the same pending user. The first approves; the second, still
    holding the old revision, is told the user changed and changes nothing."""
    first, _ = sign_in("admin")
    second, _ = sign_in("admin")
    pending = add_user("new@example.com", status="pending", role="user")
    loaded = _revision(second, pending.id)
    assert (
        first.post(
            f"/api/admin/users/{pending.id}/approve",
            json={"role": "tester"},
            headers={"If-Match": _revision(first, pending.id)},
        ).status_code
        == 200
    )
    stale = second.patch(
        f"/api/admin/users/{pending.id}", json={"role": "admin"}, headers={"If-Match": loaded}
    )
    assert stale.status_code == 409
    body = stale.json()
    assert body["code"] == "version_changed"
    assert "changed since you loaded it" in body["detail"]
    user = asyncio.run(platform_store.get_user(pending.id))
    assert user is not None and user.role == "tester"


# ---- problem details and correlation ids (R1.10) -----------------------------------


def test_a_403_is_problem_details_and_its_log_line_has_the_same_correlation_id(
    sign_in: SignIn,
) -> None:
    ba, _ = sign_in("BA")
    with capture_logs() as logs:
        response = ba.get("/api/admin/users", headers={"X-Correlation-Id": "cid-403"})
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["x-correlation-id"] == "cid-403"
    body = response.json()
    assert body["code"] == "missing_capability"
    assert {"type", "title", "status", "detail", "code"} <= set(body)
    assert body["status"] == 403 and body["title"] == "Forbidden"
    lines = [e for e in logs if e["event"] == "request"]
    assert lines and lines[0]["correlation_id"] == "cid-403" and lines[0]["status"] == 403


def test_validation_errors_and_unknown_routes_are_problem_details(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    invalid = admin.post("/api/projects", json={"name": ""})
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_input"
    assert invalid.json()["details"]["errors"][0]["loc"] == ["body", "name"]
    missing = admin.get("/api/no-such-route")
    assert missing.status_code == 404 and missing.json()["code"] == "not_found"


# ---- cursor paging (R1.11) ---------------------------------------------------------


def test_environments_come_back_page_by_page(
    sign_in: SignIn, platform_store: MemoryPlatformStore
) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    start = dt.datetime(2026, 12, 12, tzinfo=dt.UTC)
    for i in range(120):
        asyncio.run(
            platform_store.add_environment(
                tenant_id="default",
                project_id=shop,
                name=f"env-{i:03}",
                base_url="https://x",
                restricted=False,
                now=start + dt.timedelta(seconds=i),
            )
        )
    sizes, names, cursor = [], [], None
    while True:
        params = {"cursor": cursor} if cursor else {}
        page = admin.get(f"/api/projects/{shop}/environments", params=params).json()
        sizes.append(len(page["items"]))
        names += [e["name"] for e in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert sizes == [50, 50, 20]
    assert names == [f"env-{i:03}" for i in range(120)]


def test_paging_limits_and_broken_cursors(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    url = f"/api/projects/{shop}/environments"
    assert admin.get(url, params={"limit": 200}).status_code == 200
    assert admin.get(url, params={"limit": 201}).status_code == 422
    assert admin.get(url, params={"limit": 0}).status_code == 422
    broken = admin.get(url, params={"cursor": "junk"})
    assert broken.status_code == 422 and broken.json()["code"] == "invalid_cursor"


@pytest.mark.parametrize("path", ["/api/projects", "/api/admin/users", "/api/projects/{p}/members"])
def test_every_list_route_pages(sign_in: SignIn, path: str) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    body = admin.get(path.replace("{p}", shop), params={"limit": 1}).json()
    assert set(body) == {"items", "next_cursor"}
    assert len(body["items"]) <= 1
