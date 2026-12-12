"""The PlatformStore on Postgres. Each call is one short transaction of its own."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from testoriumz.ids import new_id
from testoriumz.platform.models import (
    IdempotencyKey,
    Project,
    ProjectEnvironment,
    ProjectMember,
    User,
    UserSession,
)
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

_UUID_CHANGES = frozenset({"approved_by"})


def _uuid(value: str | None) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _str(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)


def _user(row: User) -> UserRecord:
    return UserRecord(
        id=str(row.id),
        tenant_id=row.tenant_id,
        email=row.email,
        name=row.name,
        password_hash=row.password_hash,
        role=row.role,
        status=row.status,
        created_at=row.created_at,
        approved_by=_str(row.approved_by),
        approved_at=row.approved_at,
    )


def _session(row: UserSession) -> SessionRecord:
    return SessionRecord(
        id=str(row.id),
        user_id=str(row.user_id),
        token_digest=row.token_digest,
        created_at=row.created_at,
        last_seen_at=row.last_seen_at,
        expires_at=row.expires_at,
    )


def _project(row: Project) -> ProjectRecord:
    return ProjectRecord(
        id=str(row.id),
        tenant_id=row.tenant_id,
        name=row.name,
        description=row.description,
        base_url=row.base_url,
        created_by=str(row.created_by),
        created_at=row.created_at,
        archived_at=row.archived_at,
        privacy_mask=row.privacy_mask,
    )


def _member(row: ProjectMember) -> MemberRecord:
    return MemberRecord(
        project_id=str(row.project_id),
        user_id=str(row.user_id),
        added_by=str(row.added_by),
        added_at=row.added_at,
    )


def _idempotency(row: IdempotencyKey) -> IdempotencyRecord:
    return IdempotencyRecord(
        user_id=str(row.user_id),
        key=row.key,
        method=row.method,
        path=row.path,
        body_hash=row.body_hash,
        status_code=row.status_code,
        response=row.response,
        created_at=row.created_at,
    )


def _environment(row: ProjectEnvironment) -> EnvironmentRecord:
    return EnvironmentRecord(
        id=str(row.id),
        tenant_id=row.tenant_id,
        project_id=row.project_id,
        name=row.name,
        base_url=row.base_url,
        restricted=row.restricted,
        created_at=row.created_at,
    )


class SqlPlatformStore:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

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
        row = User(
            tenant_id=tenant_id,
            email=email,
            name=name,
            password_hash=password_hash,
            role=role,
            status=status,
            created_at=now,
        )
        try:
            async with self._sessionmaker() as session, session.begin():
                session.add(row)
        except IntegrityError:
            return None  # the email is taken in this tenant
        return _user(row)

    async def get_user(self, user_id: str) -> UserRecord | None:
        key = _uuid(user_id)
        if key is None:
            return None
        async with self._sessionmaker() as session:
            row = await session.get(User, key)
        return None if row is None else _user(row)

    async def find_user(self, tenant_id: str, email: str) -> UserRecord | None:
        async with self._sessionmaker() as session:
            row = await session.scalar(
                select(User).where(User.tenant_id == tenant_id, User.email == email)
            )
        return None if row is None else _user(row)

    async def list_users(self, tenant_id: str, status: str | None = None) -> list[UserRecord]:
        query = select(User).where(User.tenant_id == tenant_id)
        if status is not None:
            query = query.where(User.status == status)
        async with self._sessionmaker() as session:
            rows = await session.scalars(query.order_by(User.created_at, User.id))
            return [_user(r) for r in rows]

    async def update_user(
        self, user_id: str, changes: dict[str, Any], *, check: UserCheck | None = None
    ) -> UserRecord | None:
        check_user_changes(changes)
        key = _uuid(user_id)
        if key is None:
            return None
        values = {k: _uuid(v) if k in _UUID_CHANGES else v for k, v in changes.items()}
        async with self._sessionmaker() as session, session.begin():
            # The row stays locked until the commit, so the check sees what is written over.
            row = await session.get(User, key, with_for_update=True)
            if row is None:
                return None
            if check is not None:
                check(_user(row))
            for name, value in values.items():
                setattr(row, name, value)
        return _user(row)

    async def count_active_admins(self, tenant_id: str) -> int:
        async with self._sessionmaker() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.tenant_id == tenant_id, User.role == "admin", User.status == "active")
            )
        return int(count or 0)

    # sessions
    async def add_session(
        self, *, user_id: str, token_digest: str, now: dt.datetime, expires_at: dt.datetime
    ) -> SessionRecord:
        key = _uuid(user_id)
        if key is None:
            raise ValueError("Not a user id")
        row = UserSession(
            user_id=key,
            token_digest=token_digest,
            created_at=now,
            last_seen_at=now,
            expires_at=expires_at,
        )
        async with self._sessionmaker() as session, session.begin():
            session.add(row)
        return _session(row)

    async def get_session(self, token_digest: str) -> SessionRecord | None:
        async with self._sessionmaker() as session:
            row = await session.scalar(
                select(UserSession).where(UserSession.token_digest == token_digest)
            )
        return None if row is None else _session(row)

    async def extend_session(
        self, token_digest: str, *, now: dt.datetime, expires_at: dt.datetime
    ) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(UserSession)
                .where(UserSession.token_digest == token_digest)
                .values(last_seen_at=now, expires_at=expires_at)
            )

    async def delete_session(self, token_digest: str) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                delete(UserSession).where(UserSession.token_digest == token_digest)
            )

    async def delete_user_sessions(self, user_id: str, *, keep_digest: str | None = None) -> int:
        key = _uuid(user_id)
        if key is None:
            return 0
        query = delete(UserSession).where(UserSession.user_id == key)
        if keep_digest is not None:
            query = query.where(UserSession.token_digest != keep_digest)
        async with self._sessionmaker() as session, session.begin():
            result = await session.execute(query.returning(UserSession.id))
            return len(result.all())

    async def delete_expired_sessions(self, now: dt.datetime) -> int:
        async with self._sessionmaker() as session, session.begin():
            result = await session.execute(
                delete(UserSession).where(UserSession.expires_at <= now).returning(UserSession.id)
            )
            return len(result.all())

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
        creator = _uuid(created_by)
        if creator is None:
            raise ValueError("Not a user id")
        row = Project(
            tenant_id=tenant_id,
            name=name,
            description=description,
            base_url=base_url,
            created_by=creator,
            created_at=now,
        )
        async with self._sessionmaker() as session, session.begin():
            session.add(row)
            await session.flush()
            if environment is not None:
                session.add(
                    ProjectEnvironment(
                        tenant_id=tenant_id,
                        project_id=str(row.id),
                        name=environment[0],
                        base_url=environment[1],
                        restricted=False,
                        created_at=now,
                    )
                )
        return _project(row)

    async def get_project(self, tenant_id: str, project_id: str) -> ProjectRecord | None:
        key = _uuid(project_id)
        if key is None:
            return None
        async with self._sessionmaker() as session:
            row = await session.get(Project, key)
        return None if row is None or row.tenant_id != tenant_id else _project(row)

    async def set_privacy_mask(
        self, tenant_id: str, project_id: str, enabled: bool
    ) -> ProjectRecord | None:
        key = _uuid(project_id)
        if key is None:
            return None
        async with self._sessionmaker() as session, session.begin():
            row = await session.get(Project, key, with_for_update=True)
            if row is None or row.tenant_id != tenant_id:
                return None
            row.privacy_mask = enabled
            return _project(row)

    async def list_projects(self, tenant_id: str, *, member_id: str | None) -> list[ProjectRecord]:
        query = select(Project).where(Project.tenant_id == tenant_id, Project.archived_at.is_(None))
        if member_id is not None:
            member = _uuid(member_id)
            if member is None:
                return []
            query = query.join(ProjectMember, ProjectMember.project_id == Project.id).where(
                ProjectMember.user_id == member
            )
        async with self._sessionmaker() as session:
            rows = await session.scalars(query.order_by(Project.created_at, Project.id))
            return [_project(r) for r in rows]

    async def is_member(self, project_id: str, user_id: str) -> bool:
        project, user = _uuid(project_id), _uuid(user_id)
        if project is None or user is None:
            return False
        async with self._sessionmaker() as session:
            found = await session.scalar(
                select(ProjectMember.id).where(
                    ProjectMember.project_id == project, ProjectMember.user_id == user
                )
            )
        return found is not None

    async def add_member(
        self, *, project_id: str, user_id: str, added_by: str, now: dt.datetime
    ) -> MemberRecord | None:
        project, user, adder = _uuid(project_id), _uuid(user_id), _uuid(added_by)
        if project is None or user is None or adder is None:
            raise ValueError("Not a project or user id")
        if await self.is_member(project_id, user_id):
            return None
        row = ProjectMember(project_id=project, user_id=user, added_by=adder, added_at=now)
        try:
            async with self._sessionmaker() as session, session.begin():
                session.add(row)
        except IntegrityError:
            if await self.is_member(project_id, user_id):
                return None  # added at the same moment by another request
            raise
        return _member(row)

    async def remove_member(self, project_id: str, user_id: str) -> bool:
        project, user = _uuid(project_id), _uuid(user_id)
        if project is None or user is None:
            return False
        async with self._sessionmaker() as session, session.begin():
            result = await session.execute(
                delete(ProjectMember)
                .where(ProjectMember.project_id == project, ProjectMember.user_id == user)
                .returning(ProjectMember.id)
            )
            return len(result.all()) > 0

    async def list_members(self, project_id: str) -> list[MemberRecord]:
        project = _uuid(project_id)
        if project is None:
            return []
        async with self._sessionmaker() as session:
            rows = await session.scalars(
                select(ProjectMember)
                .where(ProjectMember.project_id == project)
                .order_by(ProjectMember.added_at, ProjectMember.user_id)
            )
            return [_member(r) for r in rows]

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
        row = ProjectEnvironment(
            tenant_id=tenant_id,
            project_id=project_id,
            name=name,
            base_url=base_url,
            restricted=restricted,
            created_at=now,
        )
        try:
            async with self._sessionmaker() as session, session.begin():
                session.add(row)
        except IntegrityError:
            return None  # the project already has an environment with this name
        return _environment(row)

    async def list_environments(self, tenant_id: str, project_id: str) -> list[EnvironmentRecord]:
        async with self._sessionmaker() as session:
            rows = await session.scalars(
                select(ProjectEnvironment)
                .where(
                    ProjectEnvironment.tenant_id == tenant_id,
                    ProjectEnvironment.project_id == project_id,
                )
                .order_by(ProjectEnvironment.created_at, ProjectEnvironment.id)
            )
            return [_environment(r) for r in rows]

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
        user = _uuid(user_id)
        if user is None:
            raise ValueError("Not a user id")
        # INSERT ... ON CONFLICT DO NOTHING: of two requests at the same moment, exactly
        # one claims the key; the other reads the claimed row.
        claim = (
            pg_insert(IdempotencyKey)
            .values(
                id=new_id(),
                user_id=user,
                key=key,
                method=method,
                path=path,
                body_hash=body_hash,
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "key"])
            .returning(IdempotencyKey.id)
        )
        async with self._sessionmaker() as session, session.begin():
            if (await session.execute(claim)).first() is not None:
                return None
            row = await session.scalar(
                select(IdempotencyKey).where(
                    IdempotencyKey.user_id == user, IdempotencyKey.key == key
                )
            )
        if row is None:  # released between the two statements; treat as still running
            return IdempotencyRecord(
                user_id=user_id,
                key=key,
                method=method,
                path=path,
                body_hash=body_hash,
                status_code=None,
                response=None,
                created_at=now,
            )
        return _idempotency(row)

    async def finish_idempotency_key(
        self, user_id: str, key: str, *, status_code: int, response: Any
    ) -> None:
        user = _uuid(user_id)
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(IdempotencyKey)
                .where(IdempotencyKey.user_id == user, IdempotencyKey.key == key)
                .values(status_code=status_code, response=response)
            )

    async def release_idempotency_key(self, user_id: str, key: str) -> None:
        user = _uuid(user_id)
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.user_id == user, IdempotencyKey.key == key
                )
            )

    async def delete_idempotency_keys_before(self, before: dt.datetime) -> int:
        async with self._sessionmaker() as session, session.begin():
            result = await session.execute(
                delete(IdempotencyKey)
                .where(IdempotencyKey.created_at < before)
                .returning(IdempotencyKey.id)
            )
            return len(result.all())
