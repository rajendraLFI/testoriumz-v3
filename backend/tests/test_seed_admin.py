"""The seed-admin command (decision 0004, A7) and the daily platform clean-up (A4)."""

import datetime as dt

import pytest

from testoriumz.jobs.celery_app import app as celery
from testoriumz.platform import passwords
from testoriumz.platform.memory import MemoryPlatformStore
from testoriumz.platform.seed_admin import main, seed_admin
from testoriumz.platform.tasks import CLEANUP_TASK_NAME, cleanup_platform

NOW = dt.datetime(2026, 12, 12, 9, 0, tzinfo=dt.UTC)
PASSWORD = "a long admin password"


@pytest.fixture(autouse=True)
def fast_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passwords, "_N", 16)


async def test_creates_an_active_admin() -> None:
    store = MemoryPlatformStore()
    result = await seed_admin(
        store, tenant_id="default", email=" Admin@Example.com", password=PASSWORD, now=NOW
    )
    assert result == "created"
    admin = await store.find_user("default", "admin@example.com")
    assert admin is not None and (admin.role, admin.status) == ("admin", "active")
    assert passwords.verify_password(PASSWORD, admin.password_hash)


async def test_promotes_an_existing_user_and_sets_the_password() -> None:
    store = MemoryPlatformStore()
    user = await store.add_user(
        tenant_id="default",
        email="ann@example.com",
        name="Ann",
        password_hash="scrypt$old",
        role="tester",
        status="pending",
        now=NOW,
    )
    assert user is not None
    result = await seed_admin(
        store, tenant_id="default", email="ann@example.com", password=PASSWORD, now=NOW
    )
    assert result == "promoted"
    admin = await store.get_user(user.id)
    assert admin is not None and (admin.role, admin.status, admin.name) == (
        "admin",
        "active",
        "Ann",
    )
    assert passwords.verify_password(PASSWORD, admin.password_hash)


async def test_refuses_a_weak_password() -> None:
    with pytest.raises(ValueError, match="too_short"):
        await seed_admin(
            MemoryPlatformStore(), tenant_id="default", email="a@example.com", password="x", now=NOW
        )


def test_main_needs_the_email_and_password_from_the_environment(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main({}) == 2
    assert "ADMIN_EMAIL" in capsys.readouterr().err
    assert main({"ADMIN_EMAIL": "a@example.com", "ADMIN_PASSWORD": "short"}) == 2
    assert "12" in capsys.readouterr().err


async def test_cleanup_deletes_expired_sessions_and_day_old_keys() -> None:
    store = MemoryPlatformStore()
    user = await store.add_user(
        tenant_id="default",
        email="ann@example.com",
        name="Ann",
        password_hash="h",
        role="tester",
        status="active",
        now=NOW,
    )
    assert user is not None
    await store.add_session(user_id=user.id, token_digest="old", now=NOW, expires_at=NOW)
    await store.add_session(
        user_id=user.id, token_digest="new", now=NOW, expires_at=NOW + dt.timedelta(days=1)
    )
    await store.claim_idempotency_key(
        user_id=user.id, key="old", method="POST", path="/p", body_hash="h", now=NOW
    )
    await store.claim_idempotency_key(
        user_id=user.id,
        key="new",
        method="POST",
        path="/p",
        body_hash="h",
        now=NOW + dt.timedelta(hours=23),
    )
    later = NOW + dt.timedelta(hours=25)
    assert await cleanup_platform(store, now=later) == {"sessions": 2, "idempotency_keys": 1}
    assert set(store.idempotency_keys) == {(user.id, "new")}


def test_cleanup_runs_daily_from_beat() -> None:
    schedule = celery.conf.beat_schedule["platform-cleanup"]
    assert schedule["task"] == CLEANUP_TASK_NAME and schedule["schedule"] == 24 * 3600.0
    assert CLEANUP_TASK_NAME in celery.tasks
