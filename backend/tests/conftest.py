"""Shared fixtures. Later stages reuse `settings`, `app`, `client`, `add_user` and
`sign_in`; V3a adds `object_store` and `document_store`.

Unit tests never touch Postgres, Redis or S3: the app gets in-memory stores. Signing in
works exactly as in production (decision 0004): `sign_in(role)` makes an active user and
logs in through `POST /api/auth/login`.
"""

import asyncio
import datetime as dt
from collections.abc import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testoriumz.config import Settings
from testoriumz.jobs.memory import MemoryJobStore
from testoriumz.main import create_app
from testoriumz.modules.documents.memory import MemoryDocumentStore
from testoriumz.platform import passwords
from testoriumz.platform.login_limit import MemoryLoginLimiter
from testoriumz.platform.memory import MemoryPlatformStore
from testoriumz.platform.store import UserRecord
from testoriumz.storage.memory import MemoryFiles

PASSWORD = "correct horse battery"
# What the web app sends on every call; writes without it are refused (0004, A6).
BROWSER_HEADERS = {"X-Requested-With": "tp"}


async def _ok() -> None:
    return None


@pytest.fixture
def settings() -> Settings:
    # No .env file and no real services.
    return Settings(_env_file=None, env="test", sse_poll_seconds=0.0)


@pytest.fixture
def job_store() -> MemoryJobStore:
    return MemoryJobStore()


@pytest.fixture
def enqueued() -> list[tuple[str, dict[str, object]]]:
    return []


@pytest.fixture
def platform_store() -> MemoryPlatformStore:
    return MemoryPlatformStore()


@pytest.fixture
def object_store() -> MemoryFiles:
    return MemoryFiles()


@pytest.fixture
def document_store() -> MemoryDocumentStore:
    return MemoryDocumentStore()


@pytest.fixture
def login_limiter(settings: Settings) -> MemoryLoginLimiter:
    return MemoryLoginLimiter(
        max_failures=settings.login_max_failures, window_seconds=settings.login_window_seconds
    )


@pytest.fixture
def fast_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tiny scrypt cost, so tests that sign in many times stay fast. The real cost is
    checked in test_platform_pure.py, which does not use this fixture."""
    monkeypatch.setattr(passwords, "_N", 16)


@pytest.fixture
def app(
    settings: Settings,
    job_store: MemoryJobStore,
    enqueued: list[tuple[str, dict[str, object]]],
    platform_store: MemoryPlatformStore,
    login_limiter: MemoryLoginLimiter,
    object_store: MemoryFiles,
    document_store: MemoryDocumentStore,
    fast_passwords: None,
) -> FastAPI:
    application = create_app(settings)
    application.state.health_checks = {"database": _ok}
    application.state.job_store = job_store
    application.state.enqueue = lambda name, kwargs: enqueued.append((name, kwargs))
    application.state.platform_store = platform_store
    application.state.login_limiter = login_limiter
    application.state.object_store = object_store
    application.state.document_store = document_store
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Not signed in; sends the header the web app sends."""
    with TestClient(app, raise_server_exceptions=False, headers=BROWSER_HEADERS) as test_client:
        yield test_client


@pytest.fixture
def add_user(
    platform_store: MemoryPlatformStore, settings: Settings, fast_passwords: None
) -> Callable[..., UserRecord]:
    def make(
        email: str = "ann@example.com",
        *,
        role: str = "tester",
        status: str = "active",
        name: str = "Ann",
        password: str = PASSWORD,
    ) -> UserRecord:
        user = asyncio.run(
            platform_store.add_user(
                tenant_id=settings.tenant_id,
                email=email,
                name=name,
                password_hash=passwords.hash_password(password),
                role=role,
                status=status,
                now=dt.datetime.now(dt.UTC),
            )
        )
        assert user is not None, f"{email} already exists"
        return user

    return make


@pytest.fixture
def sign_in(
    app: FastAPI, add_user: Callable[..., UserRecord]
) -> Callable[..., tuple[TestClient, UserRecord]]:
    """`sign_in("tester")` -> a client signed in as a new active tester, and the user."""
    count = 0

    def make(role: str = "admin", email: str | None = None) -> tuple[TestClient, UserRecord]:
        nonlocal count
        count += 1
        user = add_user(email or f"{role.lower()}{count}@example.com", role=role)
        signed_in = TestClient(app, raise_server_exceptions=False, headers=BROWSER_HEADERS)
        response = signed_in.post(
            "/api/auth/login", json={"email": user.email, "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        return signed_in, user

    return make
