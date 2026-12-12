"""Admin: approve users, change roles and status, set a temporary password
(decision 0004, A1, A2). Every route needs `manage_users`.

Users are versioned items (Task 1.6, R1.9): approving or changing one needs
`If-Match: <revision>`, checked on the locked row inside the update, so two admins acting
on the same user cannot both win.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel

from testoriumz.errors import ConflictError, NotFoundError
from testoriumz.platform.auth_api import Password, check_new_password, hash_in_thread
from testoriumz.platform.capabilities import Role
from testoriumz.platform.context import ContextDep, PlatformStoreDep, require, utcnow
from testoriumz.platform.conventions import (
    DEFAULT_LIMIT,
    CursorQuery,
    LimitQuery,
    Page,
    check_revision,
    page_of,
    revision_of,
)
from testoriumz.platform.store import PlatformStore, UserRecord

router = APIRouter(tags=["admin"], dependencies=[Depends(require("manage_users"))])

Status = Literal["pending", "active", "disabled"]
IfMatch = Annotated[str | None, Header()]


def user_revision(user: UserRecord) -> str:
    """Changes whenever what an admin decides about the user changes."""
    approved_at = user.approved_at.isoformat() if user.approved_at else None
    return revision_of(user.role, user.status, user.approved_by, approved_at)


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    role: str
    status: str
    created_at: dt.datetime
    approved_by: str | None
    approved_at: dt.datetime | None
    revision: str

    @classmethod
    def of(cls, user: UserRecord) -> UserOut:
        return cls(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            status=user.status,
            created_at=user.created_at,
            approved_by=user.approved_by,
            approved_at=user.approved_at,
            revision=user_revision(user),
        )


class ApproveIn(BaseModel):
    role: Role


class UserChangeIn(BaseModel):
    role: Role | None = None
    # Back to pending is not a choice: approval is a one-way step.
    status: Literal["active", "disabled"] | None = None


class TemporaryPasswordIn(BaseModel):
    password: Password


async def _user_in_tenant(store: PlatformStore, ctx: ContextDep, user_id: str) -> UserRecord:
    user = await store.get_user(user_id)
    if user is None or user.tenant_id != ctx.tenant_id:
        raise NotFoundError("user_not_found", "No such user")
    return user


def _updated(user: UserRecord | None) -> UserRecord:
    if user is None:  # deleted between the read and the write
        raise NotFoundError("user_not_found", "No such user")
    return user


@router.get("/admin/users")
async def list_users(
    ctx: ContextDep,
    store: PlatformStoreDep,
    status: Status | None = None,
    cursor: CursorQuery = None,
    limit: LimitQuery = DEFAULT_LIMIT,
) -> Page[UserOut]:
    users = await store.list_users(ctx.tenant_id, status)
    page, next_cursor = page_of(
        users, cursor=cursor, limit=limit, key=lambda u: (u.created_at, u.id)
    )
    return Page(items=[UserOut.of(u) for u in page], next_cursor=next_cursor)


@router.post("/admin/users/{user_id}/approve")
async def approve_user(
    user_id: str,
    body: ApproveIn,
    ctx: ContextDep,
    store: PlatformStoreDep,
    if_match: IfMatch = None,
) -> UserOut:
    user = await _user_in_tenant(store, ctx, user_id)

    def still_pending(current: UserRecord) -> None:
        check_revision(if_match, user_revision(current))
        if current.status != "pending":
            raise ConflictError("not_pending", "This user is not waiting for approval")

    changes = {
        "status": "active",
        "role": body.role,
        "approved_by": ctx.user_id,
        "approved_at": utcnow(),
    }
    return UserOut.of(_updated(await store.update_user(user.id, changes, check=still_pending)))


@router.patch("/admin/users/{user_id}")
async def change_user(
    user_id: str,
    body: UserChangeIn,
    ctx: ContextDep,
    store: PlatformStoreDep,
    if_match: IfMatch = None,
) -> UserOut:
    user = await _user_in_tenant(store, ctx, user_id)
    changes: dict[str, Any] = body.model_dump(exclude_none=True)
    active_admins = await store.count_active_admins(ctx.tenant_id)

    def allowed(current: UserRecord) -> None:
        check_revision(if_match, user_revision(current))
        stays_admin = changes.get("role", current.role) == "admin"
        stays_active = changes.get("status", current.status) == "active"
        is_active_admin = (current.role, current.status) == ("admin", "active")
        if is_active_admin and not (stays_admin and stays_active) and active_admins <= 1:
            raise ConflictError("last_admin", "The last active admin cannot be demoted or disabled")

    updated = _updated(await store.update_user(user.id, changes, check=allowed))
    if updated.status == "disabled":
        await store.delete_user_sessions(user.id)
    return UserOut.of(updated)


@router.post("/admin/users/{user_id}/password", status_code=204)
async def set_temporary_password(
    user_id: str, body: TemporaryPasswordIn, ctx: ContextDep, store: PlatformStoreDep
) -> Response:
    """For a forgotten password, until V3 sends email. Ends all of the user's sessions."""
    user = await _user_in_tenant(store, ctx, user_id)
    check_new_password(body.password)
    await store.update_user(user.id, {"password_hash": await hash_in_thread(body.password)})
    await store.delete_user_sessions(user.id)
    return Response(status_code=204)
