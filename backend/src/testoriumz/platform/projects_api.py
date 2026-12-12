"""Projects, members and environments (decision 0004, A9; R1.4, R1.6, R1.12).

Membership of `{project_id}` is checked by `get_context` before any route here runs;
each route then names the capability it needs.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, StringConstraints, model_validator

from testoriumz.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    NotImplementedYetError,
)
from testoriumz.platform.accounts import normalize_email
from testoriumz.platform.capabilities import bypasses_membership
from testoriumz.platform.context import ContextDep, PlatformStoreDep, require, utcnow
from testoriumz.platform.conventions import DEFAULT_LIMIT, CursorQuery, LimitQuery, Page, page_of
from testoriumz.platform.project_stage import Module, ProjectProgress, next_module, status_line
from testoriumz.platform.store import EnvironmentRecord, ProjectRecord

router = APIRouter(tags=["projects"])
log = structlog.get_logger(__name__)

Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Url = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]

# Until V9 the progress counts do not exist; every project starts here (Task S.1).
NO_PROGRESS = ProjectProgress(
    has_document=False,
    criteria_total=0,
    criteria_settled=0,
    cases_total=0,
    cases_approved=0,
    data_sets_total=0,
    data_sets_approved=0,
    run_active=False,
    has_run=False,
    last_run_blocked=0,
)


class EnvironmentIn(BaseModel):
    name: Text200
    base_url: Url
    restricted: bool = False


class FirstEnvironmentIn(BaseModel):
    name: Text200
    base_url: Url


class ProjectIn(BaseModel):
    name: Text200
    description: Annotated[str, StringConstraints(max_length=5000)] | None = None
    base_url: Url | None = None
    # The 2-step "New project" dialog creates the first environment in the same call.
    environment: FirstEnvironmentIn | None = None


class ProjectOut(BaseModel):
    id: str
    name: str
    description: str | None
    base_url: str | None
    created_at: dt.datetime
    next_module: Module
    # The one line on the project card that says why it is in that module (plan 7.1).
    status_line: str
    privacy_mask: bool

    @classmethod
    def of(cls, project: ProjectRecord) -> ProjectOut:
        return cls(
            id=project.id,
            name=project.name,
            description=project.description,
            base_url=project.base_url,
            created_at=project.created_at,
            next_module=next_module(NO_PROGRESS),
            status_line=status_line(NO_PROGRESS),
            privacy_mask=project.privacy_mask,
        )


class MemberIn(BaseModel):
    """Name the person by id or by email, exactly one. A BA cannot list users
    (`manage_users`), so the email is how they name someone."""

    user_id: str | None = None
    email: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]
        | None
    ) = None

    @model_validator(mode="after")
    def exactly_one(self) -> MemberIn:
        if (self.user_id is None) == (self.email is None):
            raise ValueError("Give either user_id or email")
        return self


class MemberOut(BaseModel):
    user_id: str
    email: str
    name: str
    role: str
    added_at: dt.datetime


class EnvironmentOut(BaseModel):
    id: str
    name: str
    base_url: str
    restricted: bool
    created_at: dt.datetime

    @classmethod
    def of(cls, environment: EnvironmentRecord) -> EnvironmentOut:
        return cls(
            id=environment.id,
            name=environment.name,
            base_url=environment.base_url,
            restricted=environment.restricted,
            created_at=environment.created_at,
        )


@router.get("/projects")
async def list_projects(
    ctx: ContextDep,
    store: PlatformStoreDep,
    cursor: CursorQuery = None,
    limit: LimitQuery = DEFAULT_LIMIT,
) -> Page[ProjectOut]:
    """The user's projects; every project for an admin."""
    member_id = None if bypasses_membership(ctx.role) else ctx.user_id
    projects = await store.list_projects(ctx.tenant_id, member_id=member_id)
    page, next_cursor = page_of(
        projects, cursor=cursor, limit=limit, key=lambda p: (p.created_at, p.id)
    )
    return Page(items=[ProjectOut.of(p) for p in page], next_cursor=next_cursor)


@router.post("/projects", status_code=201, dependencies=[Depends(require("manage_projects"))])
async def create_project(body: ProjectIn, ctx: ContextDep, store: PlatformStoreDep) -> ProjectOut:
    project = await store.add_project(
        tenant_id=ctx.tenant_id,
        name=body.name,
        description=body.description,
        base_url=body.base_url,
        created_by=ctx.user_id,
        now=utcnow(),
        environment=(body.environment.name, body.environment.base_url)
        if body.environment
        else None,
    )
    return ProjectOut.of(project)


class PrivacyMaskIn(BaseModel):
    enabled: bool


@router.put(
    "/projects/{project_id}/privacy-mask", dependencies=[Depends(require("manage_projects"))]
)
async def set_privacy_mask(
    project_id: str, body: PrivacyMaskIn, ctx: ContextDep, store: PlatformStoreDep
) -> ProjectOut:
    """Masking before AI calls, on or off for this project (decision 0003, M5)."""
    if not bypasses_membership(ctx.role):
        raise ForbiddenError("admin_only", "Only an admin can change the privacy mask")
    project = await store.set_privacy_mask(ctx.tenant_id, project_id, body.enabled)
    if project is None:
        raise NotFoundError("project_not_found", "No such project")
    log.info("privacy_mask_changed", project_id=project_id, by=ctx.user_id, enabled=body.enabled)
    return ProjectOut.of(project)


@router.get("/projects/{project_id}/members", dependencies=[Depends(require("view"))])
async def list_members(
    project_id: str,
    ctx: ContextDep,
    store: PlatformStoreDep,
    cursor: CursorQuery = None,
    limit: LimitQuery = DEFAULT_LIMIT,
) -> Page[MemberOut]:
    members = await store.list_members(project_id)
    page, next_cursor = page_of(
        members, cursor=cursor, limit=limit, key=lambda m: (m.added_at, m.user_id)
    )
    found = []
    for member in page:
        user = await store.get_user(member.user_id)
        if user is not None:
            found.append(
                MemberOut(
                    user_id=user.id,
                    email=user.email,
                    name=user.name,
                    role=user.role,
                    added_at=member.added_at,
                )
            )
    return Page(items=found, next_cursor=next_cursor)


@router.post(
    "/projects/{project_id}/members",
    status_code=201,
    dependencies=[Depends(require("manage_members"))],
)
async def add_member(
    project_id: str, body: MemberIn, ctx: ContextDep, store: PlatformStoreDep
) -> MemberOut:
    if body.email is not None:
        user = await store.find_user(ctx.tenant_id, normalize_email(body.email))
    else:
        user = await store.get_user(body.user_id or "")
    if user is None or user.tenant_id != ctx.tenant_id:
        raise NotFoundError("user_not_found", "No such user")
    member = await store.add_member(
        project_id=project_id, user_id=user.id, added_by=ctx.user_id, now=utcnow()
    )
    if member is None:
        raise ConflictError("already_member", "This user is already a member")
    return MemberOut(
        user_id=user.id, email=user.email, name=user.name, role=user.role, added_at=member.added_at
    )


@router.delete(
    "/projects/{project_id}/members/{user_id}",
    status_code=204,
    dependencies=[Depends(require("manage_members"))],
)
async def remove_member(
    project_id: str, user_id: str, ctx: ContextDep, store: PlatformStoreDep
) -> Response:
    if not await store.remove_member(project_id, user_id):
        raise NotFoundError("not_a_member", "This user is not a member")
    return Response(status_code=204)


@router.get("/projects/{project_id}/environments", dependencies=[Depends(require("view"))])
async def list_environments(
    project_id: str,
    ctx: ContextDep,
    store: PlatformStoreDep,
    cursor: CursorQuery = None,
    limit: LimitQuery = DEFAULT_LIMIT,
) -> Page[EnvironmentOut]:
    environments = await store.list_environments(ctx.tenant_id, project_id)
    page, next_cursor = page_of(
        environments, cursor=cursor, limit=limit, key=lambda e: (e.created_at, e.id)
    )
    return Page(items=[EnvironmentOut.of(e) for e in page], next_cursor=next_cursor)


@router.post(
    "/projects/{project_id}/environments",
    status_code=201,
    dependencies=[Depends(require("manage_projects"))],
)
async def add_environment(
    project_id: str, body: EnvironmentIn, ctx: ContextDep, store: PlatformStoreDep
) -> EnvironmentOut:
    if body.restricted and not bypasses_membership(ctx.role):
        raise ForbiddenError("admin_only", "Only an admin can restrict an environment")
    environment = await store.add_environment(
        tenant_id=ctx.tenant_id,
        project_id=project_id,
        name=body.name,
        base_url=body.base_url,
        restricted=body.restricted,
        now=utcnow(),
    )
    if environment is None:
        raise ConflictError("environment_exists", "This project already has that environment")
    return EnvironmentOut.of(environment)


@router.post("/projects/{project_id}/runs", dependencies=[Depends(require("execute"))])
async def start_run(project_id: str, ctx: ContextDep) -> None:
    """A stub until V4, so the capability check (R1.6) can be tested now."""
    raise NotImplementedYetError("not_implemented", "Test runs arrive in a later stage (V4)")
