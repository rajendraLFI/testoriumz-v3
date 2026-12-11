"""Shared fixtures. Later stages reuse `settings`, `app` and `client`."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testoriumz.config import Settings
from testoriumz.jobs.memory import MemoryJobStore
from testoriumz.main import create_app


async def _ok() -> None:
    return None


@pytest.fixture
def settings() -> Settings:
    # No .env file and no real services: unit tests never touch Postgres, Redis or S3.
    return Settings(_env_file=None, env="test", dev_auth=True, sse_poll_seconds=0.0)


@pytest.fixture
def job_store() -> MemoryJobStore:
    return MemoryJobStore()


@pytest.fixture
def enqueued() -> list[tuple[str, dict[str, object]]]:
    return []


@pytest.fixture
def app(
    settings: Settings,
    job_store: MemoryJobStore,
    enqueued: list[tuple[str, dict[str, object]]],
) -> FastAPI:
    application = create_app(settings)
    application.state.health_checks = {"database": _ok}
    application.state.job_store = job_store
    application.state.enqueue = lambda name, kwargs: enqueued.append((name, kwargs))
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
