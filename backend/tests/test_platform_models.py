"""The platform tables' definitions (Task 1.3). No database needed; the live migration test
checks that Postgres enforces the same rules."""

import pytest
from sqlalchemy import CheckConstraint, Table, UniqueConstraint

from testoriumz.db.all_models import Base
from testoriumz.platform.capabilities import ROLES
from testoriumz.platform.models import USER_STATUSES

PLATFORM_TABLES = {
    "users": {
        "id",
        "tenant_id",
        "email",
        "name",
        "password_hash",
        "role",
        "status",
        "created_at",
        "approved_by",
        "approved_at",
    },
    "user_sessions": {"id", "user_id", "token_digest", "created_at", "last_seen_at", "expires_at"},
    "projects": {
        "id",
        "tenant_id",
        "name",
        "description",
        "base_url",
        "created_by",
        "created_at",
        "archived_at",
        "privacy_mask",
    },
    "project_members": {"id", "project_id", "user_id", "added_by", "added_at"},
    "project_environments": {
        "id",
        "tenant_id",
        "project_id",
        "name",
        "base_url",
        "restricted",
        "created_at",
    },
    "idempotency_keys": {
        "id",
        "user_id",
        "key",
        "method",
        "path",
        "body_hash",
        "status_code",
        "response",
        "created_at",
    },
}


def _table(name: str) -> Table:
    return Base.metadata.tables[name]


def _unique_sets(table: Table) -> set[tuple[str, ...]]:
    found = {
        tuple(c.name for c in con.columns)
        for con in table.constraints
        if isinstance(con, UniqueConstraint)
    }
    found |= {tuple(c.name for c in ix.columns) for ix in table.indexes if ix.unique}
    found |= {(c.name,) for c in table.columns if c.unique}
    return found


def _checks(table: Table) -> dict[str, str]:
    return {
        str(con.name): str(con.sqltext)
        for con in table.constraints
        if isinstance(con, CheckConstraint)
    }


@pytest.mark.parametrize("name", sorted(PLATFORM_TABLES))
def test_platform_table_has_the_planned_columns(name: str) -> None:
    assert {c.name for c in _table(name).columns} == PLATFORM_TABLES[name]


def test_user_email_is_unique_per_tenant() -> None:
    assert ("tenant_id", "email") in _unique_sets(_table("users"))


def test_user_role_and_status_allow_only_known_values() -> None:
    checks = _checks(_table("users"))
    assert checks["ck_users_role_allowed"] == "role IN (" + ", ".join(f"'{r}'" for r in ROLES) + ")"
    assert checks["ck_users_status_allowed"] == "status IN ('pending', 'active', 'disabled')"
    assert USER_STATUSES == ("pending", "active", "disabled")


def test_session_token_digest_is_unique() -> None:
    assert ("token_digest",) in _unique_sets(_table("user_sessions"))


def test_a_user_is_a_member_of_a_project_once() -> None:
    assert ("project_id", "user_id") in _unique_sets(_table("project_members"))


def test_environment_names_are_unique_per_project() -> None:
    assert ("project_id", "name") in _unique_sets(_table("project_environments"))


def test_environment_restricted_defaults_to_false() -> None:
    restricted = _table("project_environments").c.restricted
    assert not restricted.nullable
    assert restricted.default is not None and restricted.default.arg is False  # type: ignore[attr-defined]
    assert restricted.server_default is not None


def test_platform_foreign_keys_refuse_deletes() -> None:
    expected = {
        ("user_sessions", "user_id", "users"),
        ("users", "approved_by", "users"),
        ("projects", "created_by", "users"),
        ("project_members", "project_id", "projects"),
        ("project_members", "user_id", "users"),
        ("project_members", "added_by", "users"),
        ("idempotency_keys", "user_id", "users"),
    }
    found = set()
    for name in PLATFORM_TABLES:
        for fk in _table(name).foreign_keys:
            assert fk.ondelete == "RESTRICT", fk
            found.add((name, fk.parent.name, fk.column.table.name))
    assert found == expected


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("users", "approved_by"),
        ("users", "approved_at"),
        ("projects", "description"),
        ("projects", "base_url"),
        ("projects", "archived_at"),
    ],
)
def test_optional_columns_are_nullable(table: str, column: str) -> None:
    assert _table(table).c[column].nullable


def test_required_columns_are_not_nullable() -> None:
    optional = {
        ("idempotency_keys", "status_code"),
        ("idempotency_keys", "response"),
        ("users", "approved_by"),
        ("users", "approved_at"),
        ("projects", "description"),
        ("projects", "base_url"),
        ("projects", "archived_at"),
    }
    for name, columns in PLATFORM_TABLES.items():
        for column in columns:
            if (name, column) not in optional:
                assert not _table(name).c[column].nullable, (name, column)


def test_an_idempotency_key_is_unique_per_user() -> None:
    table = _table("idempotency_keys")
    assert ("user_id", "key") in _unique_sets(table)
    assert any(ix.name == "ix_idempotency_keys_created_at" for ix in table.indexes)
