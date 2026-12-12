"""Fixtures for live tests (marker `live`): they need Postgres, Redis and MinIO running.

Run with `uv run pytest -m live -q` after `docker compose ... up postgres redis minio`.
Settings come from the environment or `.env`, as in the app.

**These tests wipe the database they use.** Point `TZ_DATABASE_URL` at a separate
database (for example `tzv3_test`), never at the one the running stack uses.
"""

import asyncio
import socket
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from testoriumz.config import Settings
from testoriumz.db.session import make_engine

BACKEND = Path(__file__).resolve().parents[2]


def _reachable(url: str, default_port: int) -> bool:
    parts = urlsplit(url)
    try:
        with socket.create_connection((parts.hostname or "", parts.port or default_port), 2):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    settings = Settings()
    if not _reachable(settings.database_url, 5432):
        pytest.fail(f"Postgres is not reachable at {urlsplit(settings.database_url).hostname}")
    return settings


@pytest.fixture(scope="session")
def alembic_config(live_settings: Settings) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.set_main_option("sqlalchemy.url", live_settings.database_url.replace("%", "%%"))
    return config


@pytest.fixture
def clean_database(live_settings: Settings) -> None:
    """Drop everything in the public schema, so each migration test starts empty."""

    async def reset() -> None:
        engine = make_engine(live_settings, null_pool=True)
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(reset())


@pytest.fixture
def migrated_database(clean_database: None, alembic_config: Config) -> None:
    """An empty database upgraded to head. Sync, so async tests can use it."""
    command.upgrade(alembic_config, "head")
