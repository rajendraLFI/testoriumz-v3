"""An in-memory PlatformStore for tests. It follows the same contract as the database."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from typing import Any

from testoriumz.ids import new_id
from testoriumz.platform.store import (
    EnvironmentRecord,
    IdempotencyRecord,
    MemberRecord,
    ProjectRecord,
    SessionRecord,
    UserCheck,
    UserRecord,
    check_user_changes,
)


class MemoryPlatformStore:
    def __init__(self) -> None:
        self.users: dict[str, UserRecord] = {}
        self.sessions: dict[str, SessionRecord] = {}  # by token digest
        self.projects: dict[str, ProjectRecord] = {}
        self.members: dict[tuple[str, str], MemberRecord] = {}
        self.environments: dict[str, EnvironmentRecord] = {}
        self.idempotency_keys: dict[tuple[str, str], IdempotencyRecord] = {}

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
        if await self.find_user(tenant_id, email):
            return None
        user = UserRecord(
            id=str(new_id()),
            tenant_id=tenant_id,
            email=email,
            name=name,
            password_hash=password_hash,
            role=role,
            status=status,
            created_at=now,
            approved_by=None,
            approved_at=None,
        )
        self.users[user.id] = user
        return user

    async def get_user(self, user_id: str) -> UserRecord | None:
        return self.users.get(user_id)

    async def find_user(self, tenant_id: str, email: str) -> UserRecord | None:
        return next(
            (u for u in self.users.values() if (u.tenant_id, u.email) == (tenant_id, email)),
            None,
        )

    async def list_users(self, tenant_id: str, status: str | None = None) -> list[UserRecord]:
        found = [
            u
            for u in self.users.values()
            if u.tenant_id == tenant_id and (status is None or u.status == status)
        ]
        return sorted(found, key=lambda u: (u.created_at, u.id))

    async def update_user(
        self, user_id: str, changes: dict[str, Any], *, check: UserCheck | None = None
    ) -> UserRecord | None:
        check_user_changes(changes)
        user = self.users.get(user_id)
        if user is None:
            return None
        if check is not None:
            check(user)
        self.users[user_id] = replace(user, **changes)
        return self.users[user_id]

    async def count_active_admins(self, tenant_id: str) -> int:
        return sum(
            1
            for u in self.users.values()
            if (u.tenant_id, u.role, u.status) == (tenant_id, "admin", "active")
        )

    # sessions
    async def add_session(
        self, *, user_id: str, token_digest: str, now: dt.datetime, expires_at: dt.datetime
    ) -> SessionRecord:
        session = SessionRecord(
            id=str(new_id()),
            user_id=user_id,
            token_digest=token_digest,
            created_at=now,
            last_seen_at=now,
            expires_at=expires_at,
        )
        self.sessions[token_digest] = session
        return session

    async def get_session(self, token_digest: str) -> SessionRecord | None:
        return self.sessions.get(token_digest)

    async def extend_session(
        self, token_digest: str, *, now: dt.datetime, expires_at: dt.datetime
    ) -> None:
        session = self.sessions.get(token_digest)
        if session is not None:
            self.sessions[token_digest] = replace(session, last_seen_at=now, expires_at=expires_at)

    async def delete_session(self, token_digest: str) -> None:
        self.sessions.pop(token_digest, None)

    async def delete_user_sessions(self, user_id: str, *, keep_digest: str | None = None) -> int:
        ended = [d for d, s in self.sessions.items() if s.user_id == user_id and d != keep_digest]
        for digest in ended:
            del self.sessions[digest]
        return len(ended)

    async def delete_expired_sessions(self, now: dt.datetime) -> int:
        expired = [d for d, s in self.sessions.items() if s.expires_at <= now]
        for digest in expired:
            del self.sessions[digest]
        return len(expired)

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
        project = ProjectRecord(
            id=str(new_id()),
            tenant_id=tenant_id,
            name=name,
            description=description,
            base_url=base_url,
            created_by=created_by,
            created_at=now,
            archived_at=None,
        )
        self.projects[project.id] = project
        if environment is not None:
            await self.add_environment(
                tenant_id=tenant_id,
                project_id=project.id,
                name=environment[0],
                base_url=environment[1],
                restricted=False,
                now=now,
            )
        return project

    async def get_project(self, tenant_id: str, project_id: str) -> ProjectRecord | None:
        project = self.projects.get(project_id)
        return project if project and project.tenant_id == tenant_id else None

    async def list_projects(self, tenant_id: str, *, member_id: str | None) -> list[ProjectRecord]:
        found = [
            p
            for p in self.projects.values()
            if p.tenant_id == tenant_id
            and p.archived_at is None
            and (member_id is None or (p.id, member_id) in self.members)
        ]
        return sorted(found, key=lambda p: (p.created_at, p.id))

    async def set_privacy_mask(
        self, tenant_id: str, project_id: str, enabled: bool
    ) -> ProjectRecord | None:
        project = await self.get_project(tenant_id, project_id)
        if project is None:
            return None
        self.projects[project_id] = replace(project, privacy_mask=enabled)
        return self.projects[project_id]

    async def is_member(self, project_id: str, user_id: str) -> bool:
        return (project_id, user_id) in self.members

    async def add_member(
        self, *, project_id: str, user_id: str, added_by: str, now: dt.datetime
    ) -> MemberRecord | None:
        if (project_id, user_id) in self.members:
            return None
        if project_id not in self.projects or user_id not in self.users:
            raise ValueError("No such project or user")
        member = MemberRecord(
            project_id=project_id, user_id=user_id, added_by=added_by, added_at=now
        )
        self.members[(project_id, user_id)] = member
        return member

    async def remove_member(self, project_id: str, user_id: str) -> bool:
        return self.members.pop((project_id, user_id), None) is not None

    async def list_members(self, project_id: str) -> list[MemberRecord]:
        found = [m for (p, _), m in self.members.items() if p == project_id]
        return sorted(found, key=lambda m: (m.added_at, m.user_id))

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
        if any((e.project_id, e.name) == (project_id, name) for e in self.environments.values()):
            return None
        environment = EnvironmentRecord(
            id=str(new_id()),
            tenant_id=tenant_id,
            project_id=project_id,
            name=name,
            base_url=base_url,
            restricted=restricted,
            created_at=now,
        )
        self.environments[environment.id] = environment
        return environment

    async def list_environments(self, tenant_id: str, project_id: str) -> list[EnvironmentRecord]:
        found = [
            e
            for e in self.environments.values()
            if (e.tenant_id, e.project_id) == (tenant_id, project_id)
        ]
        return sorted(found, key=lambda e: (e.created_at, e.id))

    # idempotency keys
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
        existing = self.idempotency_keys.get((user_id, key))
        if existing is not None:
            return existing
        self.idempotency_keys[(user_id, key)] = IdempotencyRecord(
            user_id=user_id,
            key=key,
            method=method,
            path=path,
            body_hash=body_hash,
            status_code=None,
            response=None,
            created_at=now,
        )
        return None

    async def finish_idempotency_key(
        self, user_id: str, key: str, *, status_code: int, response: Any
    ) -> None:
        record = self.idempotency_keys.get((user_id, key))
        if record is not None:
            self.idempotency_keys[(user_id, key)] = replace(
                record, status_code=status_code, response=response
            )

    async def release_idempotency_key(self, user_id: str, key: str) -> None:
        self.idempotency_keys.pop((user_id, key), None)

    async def delete_idempotency_keys_before(self, before: dt.datetime) -> int:
        old = [k for k, r in self.idempotency_keys.items() if r.created_at < before]
        for found in old:
            del self.idempotency_keys[found]
        return len(old)
