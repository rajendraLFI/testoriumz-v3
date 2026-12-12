"""Safety: an approval made on an old view of an item is refused and changes nothing
(Task 1.6, R1.9). Moved here from the V1 conventions tests (Task 2.3)."""

import asyncio
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from testoriumz.platform.memory import MemoryPlatformStore
from testoriumz.platform.store import UserRecord

pytestmark = pytest.mark.safety

SignIn = Callable[..., tuple[TestClient, UserRecord]]
AddUser = Callable[..., UserRecord]


def _revision(admin: TestClient, user_id: str) -> str:
    users = admin.get("/api/admin/users", params={"limit": 200}).json()["items"]
    return str(next(u["revision"] for u in users if u["id"] == user_id))


def test_stale_revision_approval_is_refused_and_changes_nothing(
    sign_in: SignIn, add_user: AddUser, platform_store: MemoryPlatformStore
) -> None:
    """Two admins open the same pending user. The first approves; the second, still
    holding the old revision, is told the user changed and changes nothing."""
    first, _ = sign_in("admin")
    second, _ = sign_in("admin")
    pending = add_user("new@example.com", status="pending", role="user")
    loaded = _revision(second, pending.id)
    approved = first.post(
        f"/api/admin/users/{pending.id}/approve",
        json={"role": "tester"},
        headers={"If-Match": _revision(first, pending.id)},
    )
    assert approved.status_code == 200
    stale = second.patch(
        f"/api/admin/users/{pending.id}", json={"role": "admin"}, headers={"If-Match": loaded}
    )
    assert stale.status_code == 409
    body = stale.json()
    assert body["code"] == "version_changed"
    assert "changed since you loaded it" in body["detail"]
    user = asyncio.run(platform_store.get_user(pending.id))
    assert user is not None and user.role == "tester"
