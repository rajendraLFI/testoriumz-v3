"""The PlatformStore contract (Task 1.4). Each test runs against the in-memory store (the
normal suite) and against Postgres (marker `live`), so the fake used by the API tests
behaves like the real one."""

import datetime as dt
from collections.abc import AsyncIterator

import pytest

from testoriumz.config import Settings
from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.errors import ConflictError
from testoriumz.platform.memory import MemoryPlatformStore
from testoriumz.platform.sql import SqlPlatformStore
from testoriumz.platform.store import PlatformStore, UserRecord

NOW = dt.datetime(2026, 12, 12, 9, 0, tzinfo=dt.UTC)
LATER = NOW + dt.timedelta(days=14)
NOT_AN_ID = "not-a-uuid"
MISSING_ID = "01970000-0000-7000-8000-000000000000"


@pytest.fixture(params=["memory", pytest.param("sql", marks=pytest.mark.live)])
def store_kind(request: pytest.FixtureRequest) -> tuple[str, Settings | None]:
    """Sync, so the database can be reset and migrated before any event loop runs."""
    if request.param == "memory":
        return "memory", None
    request.getfixturevalue("migrated_database")
    return "sql", request.getfixturevalue("live_settings")


@pytest.fixture
async def store(store_kind: tuple[str, Settings | None]) -> AsyncIterator[PlatformStore]:
    _, settings = store_kind
    if settings is None:
        yield MemoryPlatformStore()
        return
    engine = make_engine(settings, null_pool=True)
    yield SqlPlatformStore(make_sessionmaker(engine))
    await engine.dispose()


async def _user(
    store: PlatformStore,
    email: str = "ann@example.com",
    *,
    role: str = "tester",
    status: str = "active",
    tenant_id: str = "default",
) -> UserRecord:
    user = await store.add_user(
        tenant_id=tenant_id,
        email=email,
        name="Ann",
        password_hash="scrypt$x",
        role=role,
        status=status,
        now=NOW,
    )
    assert user is not None
    return user


async def test_users_are_added_found_and_unique_per_tenant(store: PlatformStore) -> None:
    ann = await _user(store)
    assert ann.status == "active" and ann.role == "tester" and ann.created_at == NOW
    assert await store.get_user(ann.id) == ann
    assert await store.find_user("default", "ann@example.com") == ann
    assert await store.find_user("other", "ann@example.com") is None
    # the same email again in the same tenant is refused; another tenant is fine
    assert (
        await store.add_user(
            tenant_id="default",
            email="ann@example.com",
            name="Ann 2",
            password_hash="h",
            role="user",
            status="pending",
            now=NOW,
        )
        is None
    )
    assert (await _user(store, tenant_id="other")).tenant_id == "other"


async def test_unknown_or_malformed_ids_find_nothing(store: PlatformStore) -> None:
    for missing in (NOT_AN_ID, MISSING_ID):
        assert await store.get_user(missing) is None
        assert await store.update_user(missing, {"status": "active"}) is None
        assert await store.get_project("default", missing) is None
        assert not await store.is_member(missing, missing)
        assert not await store.remove_member(missing, missing)
        assert await store.list_members(missing) == []
        assert await store.list_environments("default", missing) == []


async def test_users_are_listed_by_status_and_updated(store: PlatformStore) -> None:
    admin = await _user(store, "boss@example.com", role="admin")
    pending = await _user(store, "new@example.com", role="user", status="pending")
    assert [u.email for u in await store.list_users("default")] == [
        "boss@example.com",
        "new@example.com",
    ]
    assert await store.list_users("default", status="pending") == [pending]
    assert await store.list_users("other") == []

    approved = await store.update_user(
        pending.id,
        {"status": "active", "role": "BA", "approved_by": admin.id, "approved_at": NOW},
    )
    assert approved is not None
    assert (approved.status, approved.role, approved.approved_by) == ("active", "BA", admin.id)
    assert await store.get_user(pending.id) == approved
    with pytest.raises(ValueError, match="email"):
        await store.update_user(pending.id, {"email": "x@example.com"})


async def test_active_admins_are_counted(store: PlatformStore) -> None:
    assert await store.count_active_admins("default") == 0
    await _user(store, "a@example.com", role="admin")
    await _user(store, "b@example.com", role="admin", status="disabled")
    await _user(store, "c@example.com", role="tester")
    await _user(store, "d@example.com", role="admin", tenant_id="other")
    assert await store.count_active_admins("default") == 1


async def test_sessions_are_found_extended_and_deleted(store: PlatformStore) -> None:
    ann = await _user(store)
    bob = await _user(store, "bob@example.com")
    s1 = await store.add_session(user_id=ann.id, token_digest="d1", now=NOW, expires_at=LATER)
    await store.add_session(user_id=ann.id, token_digest="d2", now=NOW, expires_at=LATER)
    await store.add_session(user_id=bob.id, token_digest="d3", now=NOW, expires_at=LATER)
    assert s1.user_id == ann.id and s1.last_seen_at == NOW
    assert await store.get_session("d1") == s1
    assert await store.get_session("nope") is None

    later = NOW + dt.timedelta(hours=2)
    await store.extend_session("d1", now=later, expires_at=later + dt.timedelta(days=14))
    extended = await store.get_session("d1")
    assert extended is not None and extended.last_seen_at == later
    assert extended.expires_at == later + dt.timedelta(days=14)

    # "end my other sessions" keeps the current one
    assert await store.delete_user_sessions(ann.id, keep_digest="d1") == 1
    assert await store.get_session("d2") is None and await store.get_session("d1") is not None
    await store.delete_session("d1")
    assert await store.get_session("d1") is None
    assert await store.get_session("d3") is not None


async def test_expired_sessions_are_cleaned_up(store: PlatformStore) -> None:
    ann = await _user(store)
    await store.add_session(user_id=ann.id, token_digest="old", now=NOW, expires_at=NOW)
    await store.add_session(user_id=ann.id, token_digest="new", now=NOW, expires_at=LATER)
    assert await store.delete_expired_sessions(NOW + dt.timedelta(seconds=1)) == 1
    assert await store.get_session("old") is None
    assert await store.get_session("new") is not None


async def test_projects_members_and_environments(store: PlatformStore) -> None:
    admin = await _user(store, "boss@example.com", role="admin")
    ann = await _user(store)
    shop = await store.add_project(
        tenant_id="default",
        name="Shop",
        description="Online shop",
        base_url="https://shop.example.com",
        created_by=admin.id,
        now=NOW,
        environment=("UAT", "https://uat.shop.example.com"),
    )
    bank = await store.add_project(
        tenant_id="default",
        name="Bank",
        description=None,
        base_url=None,
        created_by=admin.id,
        now=NOW + dt.timedelta(seconds=1),
        environment=None,
    )
    assert await store.get_project("default", shop.id) == shop
    assert await store.get_project("other", shop.id) is None
    assert [p.name for p in await store.list_projects("default", member_id=None)] == [
        "Shop",
        "Bank",
    ]
    assert await store.list_projects("default", member_id=ann.id) == []

    member = await store.add_member(project_id=shop.id, user_id=ann.id, added_by=admin.id, now=NOW)
    assert member is not None and member.user_id == ann.id
    assert (
        await store.add_member(project_id=shop.id, user_id=ann.id, added_by=admin.id, now=NOW)
        is None
    )
    assert await store.is_member(shop.id, ann.id)
    assert not await store.is_member(bank.id, ann.id)
    assert await store.list_projects("default", member_id=ann.id) == [shop]
    assert [m.user_id for m in await store.list_members(shop.id)] == [ann.id]

    envs = await store.list_environments("default", shop.id)
    assert [(e.name, e.base_url, e.restricted) for e in envs] == [
        ("UAT", "https://uat.shop.example.com", False)
    ]
    prod = await store.add_environment(
        tenant_id="default",
        project_id=shop.id,
        name="Production",
        base_url="https://shop.example.com",
        restricted=True,
        now=NOW,
    )
    assert prod is not None and prod.restricted and prod.project_id == shop.id
    duplicate = await store.add_environment(
        tenant_id="default",
        project_id=shop.id,
        name="UAT",
        base_url="https://x",
        restricted=False,
        now=NOW,
    )
    assert duplicate is None
    assert len(await store.list_environments("default", shop.id)) == 2

    assert await store.remove_member(shop.id, ann.id)
    assert not await store.remove_member(shop.id, ann.id)
    assert await store.list_projects("default", member_id=ann.id) == []


async def test_the_privacy_mask_is_on_by_default_and_can_be_turned_off(
    store: PlatformStore,
) -> None:
    admin = await _user(store, "boss@example.com", role="admin")
    shop = await store.add_project(
        tenant_id="default",
        name="Shop",
        description=None,
        base_url=None,
        created_by=admin.id,
        now=NOW,
        environment=None,
    )
    assert shop.privacy_mask is True
    off = await store.set_privacy_mask("default", shop.id, False)
    assert off is not None and off.privacy_mask is False
    found = await store.get_project("default", shop.id)
    assert found is not None and found.privacy_mask is False
    assert await store.set_privacy_mask("other-tenant", shop.id, True) is None
    assert await store.set_privacy_mask("default", "not-an-id", True) is None


async def test_update_user_runs_its_check_on_the_current_row(store: PlatformStore) -> None:
    """The revision check runs inside the update, on the row as it is now, so two admins
    cannot both win (R1.9)."""
    ann = await _user(store, status="pending")
    seen: list[str] = []

    def stale(current: UserRecord) -> None:
        seen.append(current.status)
        raise ConflictError("version_changed", "changed")

    with pytest.raises(ConflictError):
        await store.update_user(ann.id, {"status": "active"}, check=stale)
    assert seen == ["pending"]
    unchanged = await store.get_user(ann.id)
    assert unchanged is not None and unchanged.status == "pending"
    changed = await store.update_user(ann.id, {"status": "active"}, check=lambda current: None)
    assert changed is not None and changed.status == "active"


async def test_idempotency_keys_are_claimed_once_finished_and_released(
    store: PlatformStore,
) -> None:
    ann = await _user(store)
    bob = await _user(store, "bob@example.com")
    claim = {"key": "k-1", "method": "POST", "path": "/api/projects", "body_hash": "h1", "now": NOW}
    assert await store.claim_idempotency_key(user_id=ann.id, **claim) is None  # claimed
    running = await store.claim_idempotency_key(user_id=ann.id, **claim)
    assert running is not None and running.status_code is None and running.body_hash == "h1"
    # another user's key with the same text is separate
    assert await store.claim_idempotency_key(user_id=bob.id, **claim) is None

    await store.finish_idempotency_key(ann.id, "k-1", status_code=201, response={"id": "p1"})
    done = await store.claim_idempotency_key(user_id=ann.id, **claim)
    assert done is not None and (done.status_code, done.response) == (201, {"id": "p1"})
    assert (done.method, done.path) == ("POST", "/api/projects")

    await store.release_idempotency_key(bob.id, "k-1")
    assert await store.claim_idempotency_key(user_id=bob.id, **claim) is None


async def test_old_idempotency_keys_are_cleaned_up(store: PlatformStore) -> None:
    ann = await _user(store)
    old = {"method": "POST", "path": "/p", "body_hash": "h", "now": NOW}
    await store.claim_idempotency_key(user_id=ann.id, key="old", **old)
    await store.claim_idempotency_key(
        user_id=ann.id, key="new", **(old | {"now": NOW + dt.timedelta(days=2)})
    )
    assert await store.delete_idempotency_keys_before(NOW + dt.timedelta(days=1)) == 1
    assert await store.claim_idempotency_key(user_id=ann.id, key="old", **old) is None
    kept = await store.claim_idempotency_key(user_id=ann.id, key="new", **old)
    assert kept is not None
