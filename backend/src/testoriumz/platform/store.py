"""What the platform routes need from storage (decision 0004). Two versions: the database
(`platform/sql.py`) and memory for tests (`platform/memory.py`). One contract test
(`tests/live/test_platform_store.py`) runs against both.

Ids are strings at this boundary. An id that is not a valid UUID finds nothing.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

# The user fields an update may change. Email, tenant and creation time never change.
USER_CHANGES = frozenset({"name", "password_hash", "role", "status", "approved_by", "approved_at"})


@dataclass(frozen=True)
class UserRecord:
    id: str
    tenant_id: str
    email: str
    name: str
    password_hash: str
    role: str
    status: str
    created_at: dt.datetime
    approved_by: str | None
    approved_at: dt.datetime | None


@dataclass(frozen=True)
class SessionRecord:
    id: str
    user_id: str
    token_digest: str
    created_at: dt.datetime
    last_seen_at: dt.datetime
    expires_at: dt.datetime


@dataclass(frozen=True)
class ProjectRecord:
    id: str
    tenant_id: str
    name: str
    description: str | None
    base_url: str | None
    created_by: str
    created_at: dt.datetime
    archived_at: dt.datetime | None
    privacy_mask: bool = True


@dataclass(frozen=True)
class MemberRecord:
    project_id: str
    user_id: str
    added_by: str
    added_at: dt.datetime


@dataclass(frozen=True)
class EnvironmentRecord:
    id: str
    tenant_id: str
    project_id: str
    name: str
    base_url: str
    restricted: bool
    created_at: dt.datetime


@dataclass(frozen=True)
class IdempotencyRecord:
    """A claimed key (Task 1.6). `status_code` is None while the first request runs."""

    user_id: str
    key: str
    method: str
    path: str
    body_hash: str
    status_code: int | None
    response: Any
    created_at: dt.datetime


# Runs on the current row inside the update; raise to refuse the change (e.g. a stale
# revision, R1.9).
UserCheck = Callable[[UserRecord], None]


def check_user_changes(changes: dict[str, Any]) -> None:
    unknown = set(changes) - USER_CHANGES
    if unknown:
        raise ValueError(f"These user fields cannot be changed: {', '.join(sorted(unknown))}")


class PlatformStore(Protocol):
    # users
    async def add_user(
        self,
        *,
        tenant_id: str,
        email: str,
        name: str,
        password_hash: str,
        role: str,
        status: str,
        now: dt.datetime,
    ) -> UserRecord | None:
        """None when the email is already taken in the tenant."""
        ...

    async def get_user(self, user_id: str) -> UserRecord | None: ...

    async def find_user(self, tenant_id: str, email: str) -> UserRecord | None: ...

    async def list_users(self, tenant_id: str, status: str | None = None) -> list[UserRecord]:
        """Oldest first (time, then id), the order the list cursors use."""
        ...

    async def update_user(
        self, user_id: str, changes: dict[str, Any], *, check: UserCheck | None = None
    ) -> UserRecord | None:
        """Changes only the fields in USER_CHANGES; raises ValueError for any other.
        `check` runs on the locked current row first; if it raises, nothing changes."""
        ...

    async def count_active_admins(self, tenant_id: str) -> int: ...

    # sessions
    async def add_session(
        self, *, user_id: str, token_digest: str, now: dt.datetime, expires_at: dt.datetime
    ) -> SessionRecord: ...

    async def get_session(self, token_digest: str) -> SessionRecord | None: ...

    async def extend_session(
        self, token_digest: str, *, now: dt.datetime, expires_at: dt.datetime
    ) -> None: ...

    async def delete_session(self, token_digest: str) -> None: ...

    async def delete_user_sessions(self, user_id: str, *, keep_digest: str | None = None) -> int:
        """Ends all of a user's sessions, except `keep_digest`. Returns how many ended."""
        ...

    async def delete_expired_sessions(self, now: dt.datetime) -> int: ...

    # projects
    async def add_project(
        self,
        *,
        tenant_id: str,
        name: str,
        description: str | None,
        base_url: str | None,
        created_by: str,
        now: dt.datetime,
        environment: tuple[str, str] | None,
    ) -> ProjectRecord:
        """Creates the project and, if given, its first environment (name, base URL)."""
        ...

    async def get_project(self, tenant_id: str, project_id: str) -> ProjectRecord | None: ...

    async def list_projects(self, tenant_id: str, *, member_id: str | None) -> list[ProjectRecord]:
        """Projects that are not archived, oldest first: all of them when `member_id` is
        None, otherwise only those the user is a member of."""
        ...

    async def set_privacy_mask(
        self, tenant_id: str, project_id: str, enabled: bool
    ) -> ProjectRecord | None:
        """None when the tenant has no such project."""
        ...

    async def is_member(self, project_id: str, user_id: str) -> bool: ...

    async def add_member(
        self, *, project_id: str, user_id: str, added_by: str, now: dt.datetime
    ) -> MemberRecord | None:
        """None when the user is already a member."""
        ...

    async def remove_member(self, project_id: str, user_id: str) -> bool: ...

    async def list_members(self, project_id: str) -> list[MemberRecord]: ...

    # environments
    async def add_environment(
        self,
        *,
        tenant_id: str,
        project_id: str,
        name: str,
        base_url: str,
        restricted: bool,
        now: dt.datetime,
    ) -> EnvironmentRecord | None:
        """None when the project already has an environment with this name."""
        ...

    async def list_environments(self, tenant_id: str, project_id: str) -> list[EnvironmentRecord]:
        """Oldest first (time, then id)."""
        ...

    # idempotency keys (Task 1.6)
    async def claim_idempotency_key(
        self,
        *,
        user_id: str,
        key: str,
        method: str,
        path: str,
        body_hash: str,
        now: dt.datetime,
    ) -> IdempotencyRecord | None:
        """Claims the key and returns None, or returns the existing record untouched."""
        ...

    async def finish_idempotency_key(
        self, user_id: str, key: str, *, status_code: int, response: Any
    ) -> None: ...

    async def release_idempotency_key(self, user_id: str, key: str) -> None: ...

    async def delete_idempotency_keys_before(self, before: dt.datetime) -> int: ...
