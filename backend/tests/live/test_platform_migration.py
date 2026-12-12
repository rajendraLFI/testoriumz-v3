"""Migration 0002 against real Postgres (Task 1.3): it goes up, down one step and up again
with no schema difference, and the database itself enforces the platform rules."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from testoriumz.config import Settings
from testoriumz.db.all_models import Base
from testoriumz.db.session import make_engine

pytestmark = pytest.mark.live

PLATFORM_TABLES = {"users", "user_sessions", "projects", "project_members", "project_environments"}


def _with_connection[T](settings: Settings, work: Callable[[AsyncConnection], Awaitable[T]]) -> T:
    async def run() -> T:
        engine = make_engine(settings, null_pool=True)
        try:
            async with engine.connect() as conn:
                return await work(conn)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _tables(settings: Settings) -> set[str]:
    async def work(conn: AsyncConnection) -> set[str]:
        rows = await conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        )
        return {r[0] for r in rows}

    return _with_connection(settings, work)


def _schema_diff(settings: Settings) -> list[Any]:
    def compare(conn: Connection) -> list[Any]:
        return list(compare_metadata(MigrationContext.configure(conn), Base.metadata))

    async def work(conn: AsyncConnection) -> list[Any]:
        return await conn.run_sync(compare)

    return _with_connection(settings, work)


@pytest.mark.usefixtures("clean_database")
def test_0002_upgrades_downgrades_to_0001_and_upgrades_again(
    alembic_config: Config, live_settings: Settings
) -> None:
    command.upgrade(alembic_config, "head")
    assert PLATFORM_TABLES <= _tables(live_settings)

    command.downgrade(alembic_config, "0001")
    left = _tables(live_settings)
    assert not PLATFORM_TABLES & left
    assert {"job_runs", "audit_log"} <= left

    command.upgrade(alembic_config, "head")
    assert _schema_diff(live_settings) == []


_USER = (
    "INSERT INTO users (id, tenant_id, email, name, password_hash, role, status, created_at)"
    " VALUES (:id, :tenant, :email, 'Ann', 'scrypt$x', :role, :status, now())"
)


def _refused(settings: Settings, statements: list[tuple[str, dict[str, Any]]]) -> bool:
    """Runs the statements in one transaction, which is always rolled back. True when the
    database refused the last one."""

    async def work(conn: AsyncConnection) -> bool:
        transaction = await conn.begin()
        try:
            for sql, params in statements[:-1]:
                await conn.execute(text(sql), params)
            try:
                await conn.execute(text(statements[-1][0]), statements[-1][1])
            except IntegrityError:
                return True
            return False
        finally:
            await transaction.rollback()

    return _with_connection(settings, work)


def _user(email: str = "ann@example.com", **changes: str) -> tuple[str, dict[str, Any]]:
    params = {"id": uuid.uuid4(), "tenant": "default", "email": email, "role": "tester"}
    params |= {"status": "pending"} | changes
    return _USER, params


@pytest.mark.usefixtures("migrated_database")
def test_database_enforces_the_platform_rules(live_settings: Settings) -> None:
    ok = _user()
    assert not _refused(live_settings, [ok])
    # role and status allow only known values
    assert _refused(live_settings, [_user(role="owner")])
    assert _refused(live_settings, [_user(status="deleted")])
    # one email per tenant; the same email in another tenant is fine
    assert _refused(live_settings, [ok, _user()])
    assert not _refused(live_settings, [ok, _user(tenant="other")])

    user_id = ok[1]["id"]
    project_id = uuid.uuid4()
    project = (
        "INSERT INTO projects (id, tenant_id, name, created_by, created_at)"
        " VALUES (:id, 'default', 'Shop', :by, now())",
        {"id": project_id, "by": user_id},
    )
    member = (
        "INSERT INTO project_members (id, project_id, user_id, added_by, added_at)"
        " VALUES (gen_random_uuid(), :p, :u, :u, now())",
        {"p": project_id, "u": user_id},
    )
    # a user is a member of a project once
    assert not _refused(live_settings, [ok, project, member])
    assert _refused(live_settings, [ok, project, member, member])
    # a member row needs a real project and user
    assert _refused(live_settings, [ok, (member[0], {"p": uuid.uuid4(), "u": user_id})])

    environment = (
        "INSERT INTO project_environments (id, tenant_id, project_id, name, base_url, created_at)"
        " VALUES (gen_random_uuid(), 'default', :p, 'UAT', 'https://uat.example.com', now())",
        {"p": str(project_id)},
    )
    # environment names are unique per project
    assert _refused(live_settings, [environment, environment])

    session = (
        "INSERT INTO user_sessions"
        " (id, user_id, token_digest, created_at, last_seen_at, expires_at)"
        " VALUES (gen_random_uuid(), :u, 'digest', now(), now(), now())",
        {"u": user_id},
    )
    # a token digest belongs to one session only
    assert not _refused(live_settings, [ok, session])
    assert _refused(live_settings, [ok, session, session])
    # deleting a user who still has a session is refused (ON DELETE RESTRICT)
    delete_user = ("DELETE FROM users WHERE id = :u", {"u": user_id})
    assert _refused(live_settings, [ok, session, delete_user])


@pytest.mark.usefixtures("migrated_database")
def test_new_environment_is_not_restricted_by_default(live_settings: Settings) -> None:
    async def work(conn: AsyncConnection) -> bool:
        transaction = await conn.begin()
        try:
            await conn.execute(
                text(
                    "INSERT INTO project_environments"
                    " (id, tenant_id, project_id, name, base_url, created_at)"
                    " VALUES (gen_random_uuid(), 'default', 'p1', 'UAT', 'https://x', now())"
                )
            )
            restricted = (
                await conn.execute(text("SELECT restricted FROM project_environments"))
            ).scalar_one()
            return bool(restricted)
        finally:
            await transaction.rollback()

    assert _with_connection(live_settings, work) is False


@pytest.mark.usefixtures("clean_database")
def test_0003_adds_idempotency_keys_and_goes_back_to_0002(
    alembic_config: Config, live_settings: Settings
) -> None:
    command.upgrade(alembic_config, "head")
    assert "idempotency_keys" in _tables(live_settings)
    command.downgrade(alembic_config, "0002")
    left = _tables(live_settings)
    assert "idempotency_keys" not in left and PLATFORM_TABLES <= left
    command.upgrade(alembic_config, "head")
    assert _schema_diff(live_settings) == []


def _project_columns(settings: Settings) -> set[str]:
    async def work(conn: AsyncConnection) -> set[str]:
        rows = await conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name = 'projects'"
            )
        )
        return {r[0] for r in rows}

    return _with_connection(settings, work)


@pytest.mark.usefixtures("clean_database")
def test_0004_adds_the_privacy_mask_and_goes_back_to_0003(
    alembic_config: Config, live_settings: Settings
) -> None:
    command.upgrade(alembic_config, "head")
    assert "privacy_mask" in _project_columns(live_settings)
    command.downgrade(alembic_config, "0003")
    assert "privacy_mask" not in _project_columns(live_settings)
    command.upgrade(alembic_config, "head")
    assert _schema_diff(live_settings) == []


DOCUMENT_TABLES = {"documents", "document_versions", "blocks"}


@pytest.mark.usefixtures("clean_database")
def test_0005_adds_the_document_tables_and_goes_back_to_0004(
    alembic_config: Config, live_settings: Settings
) -> None:
    command.upgrade(alembic_config, "head")
    assert DOCUMENT_TABLES <= _tables(live_settings)
    command.downgrade(alembic_config, "0004")
    assert not DOCUMENT_TABLES & _tables(live_settings)
    command.upgrade(alembic_config, "head")
    assert _schema_diff(live_settings) == []


_DOCUMENT = (
    "INSERT INTO documents (id, tenant_id, project_id, title, title_stem, created_by, created_at)"
    " VALUES (:id, 'default', 'p1', 'Shop', 'shop', 'u1', now())"
)
_VERSION = (
    "INSERT INTO document_versions (id, tenant_id, project_id, document_id, number, sha256,"
    " file_key, file_name, media_type, size, parse_status, review_status, quarantine_reasons,"
    " parser, uploaded_by, created_at)"
    " VALUES (gen_random_uuid(), 'default', 'p1', :document, :number, 'aaa', 'k', 'Shop.pdf',"
    " 'application/pdf', 1, :parse, 'clear', '[]', '{}', 'u1', now())"
)


@pytest.mark.usefixtures("migrated_database")
def test_the_database_enforces_the_document_rules(live_settings: Settings) -> None:
    document = uuid.uuid4()

    def version(number: int, parse: str = "queued") -> tuple[str, dict[str, Any]]:
        return _VERSION, {"document": document, "number": number, "parse": parse}

    start = [(_DOCUMENT, {"id": document}), version(1)]
    assert _refused(live_settings, [*start, version(1)])  # the same number twice
    assert _refused(live_settings, [*start[:1], version(2, parse="done")])
    assert not _refused(live_settings, [*start, version(2)])
    missing = (_VERSION, {"document": uuid.uuid4(), "number": 1, "parse": "queued"})
    assert _refused(live_settings, [missing])  # no such document
