"""Sign-in, sessions, capabilities and project scope over HTTP (Task 1.4; decision 0004).

Uses the V0 `client` fixture with the in-memory platform store. `sign_in(role)` gives a
separate signed-in client per user.
"""

import asyncio
import dataclasses
import datetime as dt
from collections.abc import Callable
from http.cookies import SimpleCookie

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from structlog.testing import capture_logs

from testoriumz import main
from testoriumz.config import Settings
from testoriumz.main import create_app
from testoriumz.platform.capabilities import CAPABILITIES
from testoriumz.platform.login_limit import MemoryLoginLimiter
from testoriumz.platform.memory import MemoryPlatformStore
from testoriumz.platform.store import UserRecord
from testoriumz.platform.tokens import token_digest

PASSWORD = "correct horse battery"  # the one the `add_user` fixture uses
AddUser = Callable[..., UserRecord]
SignIn = Callable[..., tuple[TestClient, UserRecord]]
MISSING_ID = "01970000-0000-7000-8000-000000000000"
OPEN_ROUTES = {
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    ("GET", "/api/health"),
}


def code(response: httpx.Response) -> str:
    return str(response.json()["code"])


def set_cookie(response: httpx.Response) -> str:
    return next(v for k, v in response.headers.multi_items() if k == "set-cookie")


def _login(client: TestClient, email: str, password: str = PASSWORD) -> httpx.Response:
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _project(admin: TestClient, name: str = "Shop") -> str:
    response = admin.post(
        "/api/projects",
        json={
            "name": name,
            "description": "Online shop",
            "base_url": "https://shop.example.com",
            "environment": {"name": "UAT", "base_url": "https://uat.shop.example.com"},
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _rev(admin: TestClient, user_id: str) -> dict[str, str]:
    """The If-Match header with the user's current revision (Task 1.6, R1.9)."""
    users = admin.get("/api/admin/users", params={"limit": 200}).json()["items"]
    return {"If-Match": next(u["revision"] for u in users if u["id"] == user_id)}


def _add_member(admin: TestClient, project_id: str, user: UserRecord) -> None:
    response = admin.post(f"/api/projects/{project_id}/members", json={"user_id": user.id})
    assert response.status_code == 201, response.text


# ---- closed by default (A10) -------------------------------------------------------


def test_every_route_but_the_open_ones_needs_a_session(app: FastAPI, client: TestClient) -> None:
    # The OpenAPI document lists every API route (FastAPI 0.167 keeps included routers
    # nested, so `app.routes` does not show them).
    routes = [
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    ]
    assert OPEN_ROUTES <= set(routes)
    checked = 0
    for method, path in routes:
        if (method, path) in OPEN_ROUTES:
            continue
        url = path.replace("{", "").replace("}", "")
        for name in ("job_id", "project_id", "user_id", "id"):
            url = url.replace(name, MISSING_ID)
        response = client.request(method, url, json={})
        assert response.status_code == 401, (method, path, response.text)
        assert code(response) == "not_signed_in"
        checked += 1
    assert checked >= 15


def test_an_unknown_cookie_is_not_signed_in(client: TestClient) -> None:
    client.cookies.set("tp_session", "made-up")
    assert client.get("/api/me").status_code == 401


# ---- registration (A1) -------------------------------------------------------------


def test_register_creates_a_pending_user(
    client: TestClient, platform_store: MemoryPlatformStore
) -> None:
    response = client.post(
        "/api/auth/register",
        json={"name": "Ann", "email": "  Ann@Example.COM ", "password": PASSWORD},
    )
    assert response.status_code == 202
    assert response.json() == {"status": "pending"}
    user = asyncio.run(platform_store.find_user("default", "ann@example.com"))
    assert user is not None and (user.status, user.role) == ("pending", "user")
    assert user.password_hash.startswith("scrypt$") and PASSWORD not in user.password_hash


def test_register_with_a_taken_email_answers_the_same(
    client: TestClient, add_user: AddUser, platform_store: MemoryPlatformStore
) -> None:
    add_user("ann@example.com", role="admin")
    response = client.post(
        "/api/auth/register",
        json={"name": "Imposter", "email": "ann@example.com", "password": "another password"},
    )
    assert response.status_code == 202 and response.json() == {"status": "pending"}
    user = asyncio.run(platform_store.find_user("default", "ann@example.com"))
    assert user is not None and user.role == "admin" and user.name == "Ann"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"name": "Ann", "email": "ann@example.com", "password": "short"}, "weak_password"),
        ({"name": "Ann", "email": "not-an-email", "password": PASSWORD}, "invalid_input"),
        ({"name": "", "email": "ann@example.com", "password": PASSWORD}, "invalid_input"),
    ],
)
def test_register_refuses_bad_input(
    client: TestClient, body: dict[str, str], expected: str
) -> None:
    response = client.post("/api/auth/register", json=body)
    assert response.status_code == 422 and code(response) == expected


# ---- sign in and out (A3, A4, A5) --------------------------------------------------


def test_pending_user_with_the_right_password_is_told_to_wait(
    client: TestClient, add_user: AddUser
) -> None:
    add_user("new@example.com", status="pending")
    response = _login(client, "new@example.com")
    assert response.status_code == 403 and code(response) == "awaiting_approval"
    wrong = _login(client, "new@example.com", "wrong password!!")
    assert wrong.status_code == 401 and code(wrong) == "wrong_credentials"


def test_unknown_wrong_and_disabled_all_get_the_same_answer(
    client: TestClient, add_user: AddUser
) -> None:
    add_user("ann@example.com")
    add_user("gone@example.com", status="disabled")
    answers = [
        _login(client, "nobody@example.com"),
        _login(client, "ann@example.com", "wrong password!!"),
        _login(client, "gone@example.com"),
    ]
    assert {r.status_code for r in answers} == {401}
    assert len({r.text for r in answers}) == 1
    assert code(answers[0]) == "wrong_credentials"


def test_login_sets_a_safe_session_cookie_and_stores_only_its_digest(
    client: TestClient, add_user: AddUser, platform_store: MemoryPlatformStore
) -> None:
    user = add_user("ann@example.com")
    response = _login(client, " ANN@example.com")
    assert response.status_code == 200
    assert response.json()["role"] == "tester"
    header = set_cookie(response)
    assert "HttpOnly" in header and "SameSite=lax" in header and "Path=/" in header
    assert "Secure" not in header  # TZ_ENV=test
    token = SimpleCookie(header)["tp_session"].value
    session = asyncio.run(platform_store.get_session(token_digest(token)))
    assert session is not None and session.user_id == user.id
    assert all(token not in s.token_digest for s in platform_store.sessions.values())


def test_cookie_is_secure_outside_local_and_test(
    platform_store: MemoryPlatformStore, login_limiter: MemoryLoginLimiter, add_user: AddUser
) -> None:
    add_user("ann@example.com")
    app = create_app(
        Settings(
            _env_file=None,
            env="staging",
            privacy_mask_salt="s",
            public_url="https://tz.example.com",
        )
    )
    app.state.platform_store = platform_store
    app.state.login_limiter = login_limiter
    client = TestClient(app, headers={"X-Requested-With": "tp"})
    assert "Secure" in set_cookie(_login(client, "ann@example.com"))


def test_startup_warns_when_secure_cookies_meet_a_plain_http_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # create_app configures logging, which would replace the capture below.
    monkeypatch.setattr(main, "configure_logging", lambda level: None)
    with capture_logs() as logs:
        create_app(
            Settings(
                _env_file=None,
                env="production",
                privacy_mask_salt="s",
                public_url="http://tz.local",
            )
        )
    assert any(e["event"] == "secure_cookie_without_https" for e in logs)


def test_me_shows_role_and_capabilities(sign_in: SignIn) -> None:
    tester, user = sign_in("tester")
    body = tester.get("/api/me").json()
    assert body["id"] == user.id and body["email"] == user.email and body["role"] == "tester"
    assert body["capabilities"] == sorted(
        ["view", "generate_plan", "explore", "execute", "edit_cases", "manage_credentials"]
    )
    admin, _ = sign_in("admin")
    assert admin.get("/api/me").json()["capabilities"] == sorted(CAPABILITIES)


def test_me_gives_the_role_labels_from_settings(app: FastAPI, sign_in: SignIn) -> None:
    """Role labels are display text from configuration, not code (decision 0004, A8)."""
    tester, _ = sign_in("tester")
    assert tester.get("/api/me").json()["role_labels"] == {
        "admin": "Admin",
        "BA": "Business analyst",
        "tester": "Tester",
        "user": "Viewer",
    }
    app.state.settings.role_labels = {**app.state.settings.role_labels, "BA": "Test lead"}
    assert tester.get("/api/me").json()["role_labels"]["BA"] == "Test lead"


def test_role_labels_setting_fills_the_roles_it_does_not_name() -> None:
    labels = Settings(_env_file=None, role_labels={"BA": "Test lead"}).role_labels
    assert labels == {"admin": "Admin", "BA": "Test lead", "tester": "Tester", "user": "Viewer"}


@pytest.mark.parametrize("labels", [{"lead": "Test lead"}, {"BA": "  "}])
def test_role_labels_setting_refuses_unknown_roles_and_empty_labels(
    labels: dict[str, str],
) -> None:
    with pytest.raises(ValidationError, match="TZ_ROLE_LABELS"):
        Settings(_env_file=None, role_labels=labels)


def test_logout_ends_the_session(sign_in: SignIn, platform_store: MemoryPlatformStore) -> None:
    tester, _ = sign_in("tester")
    assert len(platform_store.sessions) == 1
    response = tester.post("/api/auth/logout")
    assert response.status_code == 204
    assert 'tp_session=""' in set_cookie(response) or "Max-Age=0" in set_cookie(response)
    assert platform_store.sessions == {}
    assert tester.get("/api/me").status_code == 401


def test_too_many_failed_logins_are_blocked_then_success_clears(
    client: TestClient, add_user: AddUser, settings: Settings
) -> None:
    add_user("ann@example.com")
    for _ in range(settings.login_max_failures - 1):
        assert _login(client, "ann@example.com", "wrong password!!").status_code == 401
    # a success before the limit clears the counter
    assert _login(client, "ann@example.com").status_code == 200
    for _ in range(settings.login_max_failures):
        assert _login(client, "ann@example.com", "wrong password!!").status_code == 401
    blocked = _login(client, "ann@example.com")  # even the right password
    assert blocked.status_code == 429 and code(blocked) == "too_many_attempts"


def test_unknown_email_still_costs_one_password_check(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    from testoriumz.platform import auth_api

    monkeypatch.setattr(auth_api, "dummy_verify", lambda password: calls.append(password))
    _login(client, "nobody@example.com", "some password!!")
    assert calls == ["some password!!"]


def test_an_expired_session_is_refused(
    sign_in: SignIn, platform_store: MemoryPlatformStore
) -> None:
    tester, _ = sign_in("tester")
    digest, session = next(iter(platform_store.sessions.items()))
    platform_store.sessions[digest] = dataclasses.replace(
        session, expires_at=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
    )
    assert tester.get("/api/me").status_code == 401


def test_session_slides_at_most_once_an_hour(
    sign_in: SignIn, platform_store: MemoryPlatformStore, settings: Settings
) -> None:
    tester, _ = sign_in("tester")
    digest, session = next(iter(platform_store.sessions.items()))
    now = dt.datetime.now(dt.UTC)
    soon = now + dt.timedelta(days=1)

    recent = dataclasses.replace(
        session, last_seen_at=now - dt.timedelta(minutes=10), expires_at=soon
    )
    platform_store.sessions[digest] = recent
    assert tester.get("/api/me").status_code == 200
    assert platform_store.sessions[digest] == recent  # no write within the hour

    old = dataclasses.replace(session, last_seen_at=now - dt.timedelta(hours=2), expires_at=soon)
    platform_store.sessions[digest] = old
    response = tester.get("/api/me")
    assert response.status_code == 200
    slid = platform_store.sessions[digest]
    assert slid.expires_at >= now + dt.timedelta(days=settings.session_days) - dt.timedelta(
        minutes=1
    )
    assert "tp_session=" in set_cookie(response)  # the cookie's expiry moves with it


# ---- CSRF (A6) ---------------------------------------------------------------------


def test_writes_need_the_requested_with_header(sign_in: SignIn, add_user: AddUser) -> None:
    tester, _ = sign_in("tester")
    no_header = {"X-Requested-With": ""}
    refused = tester.post("/api/auth/logout", headers=no_header)
    assert refused.status_code == 403 and code(refused) == "csrf"
    assert tester.get("/api/me", headers=no_header).status_code == 200
    add_user("bob@example.com")
    anonymous = TestClient(tester.app)
    login = anonymous.post(
        "/api/auth/login", json={"email": "bob@example.com", "password": PASSWORD}
    )
    assert login.status_code == 403 and code(login) == "csrf"


# ---- passwords (A2) ----------------------------------------------------------------


def test_change_password_keeps_this_session_and_ends_the_others(
    app: FastAPI, sign_in: SignIn, platform_store: MemoryPlatformStore
) -> None:
    tester, user = sign_in("tester")
    other = TestClient(app, headers={"X-Requested-With": "tp"})
    assert _login(other, user.email).status_code == 200

    wrong = tester.post(
        "/api/auth/password",
        json={"current_password": "not my password", "new_password": "a brand new password"},
    )
    assert wrong.status_code == 403 and code(wrong) == "wrong_password"
    weak = tester.post(
        "/api/auth/password", json={"current_password": PASSWORD, "new_password": "short"}
    )
    assert weak.status_code == 422 and code(weak) == "weak_password"

    done = tester.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "a brand new password"},
    )
    assert done.status_code == 204
    assert tester.get("/api/me").status_code == 200
    assert other.get("/api/me").status_code == 401
    fresh = TestClient(app, headers={"X-Requested-With": "tp"})
    assert _login(fresh, user.email).status_code == 401
    assert _login(fresh, user.email, "a brand new password").status_code == 200


def test_admin_sets_a_temporary_password_and_ends_the_users_sessions(
    app: FastAPI, sign_in: SignIn
) -> None:
    admin, _ = sign_in("admin")
    tester, user = sign_in("tester")
    response = admin.post(
        f"/api/admin/users/{user.id}/password", json={"password": "temporary password"}
    )
    assert response.status_code == 204
    assert tester.get("/api/me").status_code == 401
    fresh = TestClient(app, headers={"X-Requested-With": "tp"})
    assert _login(fresh, user.email, "temporary password").status_code == 200
    weak = admin.post(f"/api/admin/users/{user.id}/password", json={"password": "short"})
    assert weak.status_code == 422 and code(weak) == "weak_password"


# ---- admin: approval, roles, status (A1, R1.2) -------------------------------------


def test_admin_approves_a_pending_user_who_then_logs_in_with_the_role(
    app: FastAPI, sign_in: SignIn, add_user: AddUser
) -> None:
    admin, admin_user = sign_in("admin")
    pending = add_user("new@example.com", status="pending", role="user")
    listed = admin.get("/api/admin/users", params={"status": "pending"}).json()["items"]
    assert [u["email"] for u in listed] == ["new@example.com"]
    assert "password_hash" not in listed[0]

    response = admin.post(
        f"/api/admin/users/{pending.id}/approve",
        json={"role": "tester"},
        headers=_rev(admin, pending.id),
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["role"], body["approved_by"]) == (
        "active",
        "tester",
        admin_user.id,
    )
    again = admin.post(
        f"/api/admin/users/{pending.id}/approve",
        json={"role": "BA"},
        headers=_rev(admin, pending.id),
    )
    assert again.status_code == 409 and code(again) == "not_pending"
    missing = admin.post(f"/api/admin/users/{MISSING_ID}/approve", json={"role": "BA"})
    assert missing.status_code == 404
    bad_role = admin.post(f"/api/admin/users/{pending.id}/approve", json={"role": "owner"})
    assert bad_role.status_code == 422

    fresh = TestClient(app, headers={"X-Requested-With": "tp"})
    assert _login(fresh, "new@example.com").json()["role"] == "tester"


def test_admin_routes_need_manage_users(sign_in: SignIn) -> None:
    ba, _ = sign_in("BA")
    response = ba.get("/api/admin/users")
    assert response.status_code == 403 and code(response) == "missing_capability"


def test_a_role_change_and_a_disable_apply_on_the_next_request(
    sign_in: SignIn, platform_store: MemoryPlatformStore
) -> None:
    admin, _ = sign_in("admin")
    tester, user = sign_in("tester")
    demoted = admin.patch(
        f"/api/admin/users/{user.id}", json={"role": "user"}, headers=_rev(admin, user.id)
    )
    assert demoted.status_code == 200
    assert tester.get("/api/me").json()["capabilities"] == ["view"]
    disabled = admin.patch(
        f"/api/admin/users/{user.id}", json={"status": "disabled"}, headers=_rev(admin, user.id)
    )
    assert disabled.status_code == 200 and disabled.json()["status"] == "disabled"
    assert tester.get("/api/me").status_code == 401
    assert all(s.user_id != user.id for s in platform_store.sessions.values())


def test_the_last_admin_cannot_be_demoted_or_disabled(sign_in: SignIn) -> None:
    admin, me = sign_in("admin")
    for change in ({"role": "tester"}, {"status": "disabled"}):
        response = admin.patch(f"/api/admin/users/{me.id}", json=change, headers=_rev(admin, me.id))
        assert response.status_code == 409 and code(response) == "last_admin"
    _, second = sign_in("admin")
    changed = admin.patch(
        f"/api/admin/users/{second.id}", json={"role": "BA"}, headers=_rev(admin, second.id)
    )
    assert changed.status_code == 200
    bad = admin.patch(
        f"/api/admin/users/{second.id}", json={"status": "pending"}, headers=_rev(admin, second.id)
    )
    assert bad.status_code == 422


# ---- projects, membership, capabilities (A8, A9, R1.4, R1.6) -----------------------


def test_admin_creates_a_project_with_its_first_environment(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    project_id = _project(admin)
    listed = admin.get("/api/projects").json()["items"]
    assert [(p["id"], p["name"], p["next_module"], p["status_line"]) for p in listed] == [
        (project_id, "Shop", "requirements", "No document yet")
    ]
    envs = admin.get(f"/api/projects/{project_id}/environments").json()["items"]
    assert [(e["name"], e["restricted"]) for e in envs] == [("UAT", False)]


def test_only_manage_projects_can_create_a_project(sign_in: SignIn) -> None:
    tester, _ = sign_in("tester")
    response = tester.post("/api/projects", json={"name": "Mine"})
    assert response.status_code == 403 and code(response) == "missing_capability"


def test_members_see_only_their_projects_and_admins_see_all(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    tester, user = sign_in("tester")
    shop, bank = _project(admin, "Shop"), _project(admin, "Bank")
    assert tester.get("/api/projects").json()["items"] == []
    _add_member(admin, shop, user)
    assert [p["id"] for p in tester.get("/api/projects").json()["items"]] == [shop]
    assert {p["id"] for p in admin.get("/api/projects").json()["items"]} == {shop, bank}


def test_project_scope_needs_membership(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    tester, user = sign_in("tester")
    shop, bank = _project(admin, "Shop"), _project(admin, "Bank")
    _add_member(admin, shop, user)

    assert tester.get(f"/api/projects/{shop}/environments").status_code == 200
    refused = tester.get(f"/api/projects/{bank}/environments")
    assert refused.status_code == 403 and code(refused) == "not_a_member"
    by_header = tester.get("/api/me", headers={"X-Project-Id": bank})
    assert by_header.status_code == 403 and code(by_header) == "not_a_member"
    mismatch = tester.get(f"/api/projects/{shop}/environments", headers={"X-Project-Id": bank})
    assert mismatch.status_code == 403
    # admins reach every project, but not one that does not exist
    assert admin.get(f"/api/projects/{bank}/environments").status_code == 200
    missing = admin.get(f"/api/projects/{MISSING_ID}/environments")
    assert missing.status_code == 404 and code(missing) == "project_not_found"
    junk = admin.get("/api/me", headers={"X-Project-Id": "not-a-uuid"})
    assert junk.status_code == 404


def test_a_ba_cannot_start_a_run_and_a_tester_reaches_the_stub(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    ba, ba_user = sign_in("BA")
    tester, tester_user = sign_in("tester")
    shop = _project(admin)
    _add_member(admin, shop, ba_user)
    _add_member(admin, shop, tester_user)
    refused = ba.post(f"/api/projects/{shop}/runs", json={})
    assert refused.status_code == 403 and code(refused) == "missing_capability"
    stub = tester.post(f"/api/projects/{shop}/runs", json={})
    assert stub.status_code == 501 and code(stub) == "not_implemented"


def test_a_ba_in_the_project_manages_its_members(sign_in: SignIn, add_user: AddUser) -> None:
    admin, _ = sign_in("admin")
    ba, ba_user = sign_in("BA")
    shop, bank = _project(admin, "Shop"), _project(admin, "Bank")
    _add_member(admin, shop, ba_user)
    carl = add_user("carl@example.com")

    added = ba.post(f"/api/projects/{shop}/members", json={"user_id": carl.id})
    assert added.status_code == 201 and added.json()["user_id"] == carl.id
    twice = ba.post(f"/api/projects/{shop}/members", json={"user_id": carl.id})
    assert twice.status_code == 409 and code(twice) == "already_member"
    unknown = ba.post(f"/api/projects/{shop}/members", json={"user_id": MISSING_ID})
    assert unknown.status_code == 404 and code(unknown) == "user_not_found"
    members = ba.get(f"/api/projects/{shop}/members").json()["items"]
    assert {m["user_id"] for m in members} == {ba_user.id, carl.id}
    assert {m["email"] for m in members} == {ba_user.email, "carl@example.com"}
    # not in Bank: membership is checked before the capability helps
    elsewhere = ba.post(f"/api/projects/{bank}/members", json={"user_id": carl.id})
    assert elsewhere.status_code == 403 and code(elsewhere) == "not_a_member"

    assert ba.delete(f"/api/projects/{shop}/members/{carl.id}").status_code == 204
    gone = ba.delete(f"/api/projects/{shop}/members/{carl.id}")
    assert gone.status_code == 404 and code(gone) == "not_a_member"


def test_a_member_can_be_added_by_email(sign_in: SignIn, add_user: AddUser) -> None:
    """A BA cannot list users (`manage_users`), so the email is how they name someone."""
    admin, _ = sign_in("admin")
    ba, ba_user = sign_in("BA")
    shop = _project(admin, "Shop")
    _add_member(admin, shop, ba_user)
    carl = add_user("carl@example.com", name="Carl")

    added = ba.post(f"/api/projects/{shop}/members", json={"email": "  Carl@Example.COM "})
    assert added.status_code == 201, added.text
    assert added.json()["user_id"] == carl.id and added.json()["name"] == "Carl"
    twice = ba.post(f"/api/projects/{shop}/members", json={"email": "carl@example.com"})
    assert twice.status_code == 409 and code(twice) == "already_member"
    unknown = ba.post(f"/api/projects/{shop}/members", json={"email": "nobody@example.com"})
    assert unknown.status_code == 404 and code(unknown) == "user_not_found"


@pytest.mark.parametrize(
    "body", [{}, {"user_id": MISSING_ID, "email": "carl@example.com"}, {"email": ""}]
)
def test_adding_a_member_needs_exactly_one_of_user_id_and_email(
    sign_in: SignIn, body: dict[str, str]
) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin, "Shop")
    response = admin.post(f"/api/projects/{shop}/members", json=body)
    assert response.status_code == 422 and code(response) == "invalid_input"


def test_environments_are_unique_and_only_admins_restrict_them(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    prod = admin.post(
        f"/api/projects/{shop}/environments",
        json={"name": "Production", "base_url": "https://shop.example.com", "restricted": True},
    )
    assert prod.status_code == 201 and prod.json()["restricted"] is True
    again = admin.post(
        f"/api/projects/{shop}/environments", json={"name": "UAT", "base_url": "https://x"}
    )
    assert again.status_code == 409 and code(again) == "environment_exists"
    tester, user = sign_in("tester")
    _add_member(admin, shop, user)
    refused = tester.post(
        f"/api/projects/{shop}/environments",
        json={"name": "Mine", "base_url": "https://x", "restricted": True},
    )
    assert refused.status_code == 403


# ---- the privacy mask switch (decision 0003, M5; R2.0d) ----------------------------


def test_masking_is_on_for_a_new_project(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    listed = admin.get("/api/projects").json()["items"]
    assert [p["privacy_mask"] for p in listed if p["id"] == shop] == [True]


def test_an_admin_turns_masking_off_and_on_and_it_is_logged(sign_in: SignIn) -> None:
    admin, user = sign_in("admin")
    shop = _project(admin)
    with capture_logs() as logs:
        off = admin.put(f"/api/projects/{shop}/privacy-mask", json={"enabled": False})
    assert off.status_code == 200 and off.json()["privacy_mask"] is False
    changed = [entry for entry in logs if entry["event"] == "privacy_mask_changed"]
    assert changed and changed[0]["project_id"] == shop and changed[0]["by"] == user.id
    assert changed[0]["enabled"] is False
    listed = admin.get("/api/projects").json()["items"]
    assert [p["privacy_mask"] for p in listed if p["id"] == shop] == [False]
    on = admin.put(f"/api/projects/{shop}/privacy-mask", json={"enabled": True})
    assert on.json()["privacy_mask"] is True


@pytest.mark.parametrize("role", ["BA", "tester", "user"])
def test_only_an_admin_changes_the_privacy_mask(sign_in: SignIn, role: str) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    other, user = sign_in(role)
    _add_member(admin, shop, user)
    refused = other.put(f"/api/projects/{shop}/privacy-mask", json={"enabled": False})
    assert refused.status_code == 403
    listed = admin.get("/api/projects").json()["items"]
    assert [p["privacy_mask"] for p in listed if p["id"] == shop] == [True]


def test_the_privacy_mask_needs_a_yes_or_no(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    shop = _project(admin)
    assert admin.put(f"/api/projects/{shop}/privacy-mask", json={}).status_code == 422


# ---- the V0 demo job (A11) ---------------------------------------------------------


def test_demo_job_is_for_admins_only(sign_in: SignIn) -> None:
    tester, _ = sign_in("tester")
    response = tester.post("/api/jobs/demo", json={})
    assert response.status_code == 403 and code(response) == "missing_capability"


def test_sign_in_helper_gives_separate_sessions(sign_in: SignIn) -> None:
    first, a = sign_in("tester")
    second, b = sign_in("tester")
    assert first.get("/api/me").json()["id"] == a.id
    assert second.get("/api/me").json()["id"] == b.id
