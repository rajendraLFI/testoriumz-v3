"""From the session cookie to a RequestContext; the capability and CSRF guards
(Task 1.4; decision 0004: A4 to A6, A9, A10).

`get_context` is mounted once over every route that is not open (see `main.py`), so a
route added later is closed even if its author forgets. Routes that need the context
take `ContextDep`; FastAPI resolves it once per request.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Awaitable, Callable
from typing import Annotated

import structlog
from fastapi import Depends, Request, Response

from testoriumz.api.context import RequestContext
from testoriumz.config import Settings
from testoriumz.errors import ForbiddenError, NotFoundError, UnauthorizedError
from testoriumz.platform.capabilities import bypasses_membership, capabilities_for
from testoriumz.platform.login_limit import LoginLimiter
from testoriumz.platform.store import PlatformStore, UserRecord
from testoriumz.platform.tokens import token_digest

SESSION_COOKIE = "tp_session"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "tp"
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SLIDE_AT_MOST_EVERY = dt.timedelta(hours=1)
NO_PROJECT = "none"


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def get_platform_store(request: Request) -> PlatformStore:
    store: PlatformStore = request.app.state.platform_store
    return store


def get_login_limiter(request: Request) -> LoginLimiter:
    limiter: LoginLimiter = request.app.state.login_limiter
    return limiter


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


PlatformStoreDep = Annotated[PlatformStore, Depends(get_platform_store)]
LoginLimiterDep = Annotated[LoginLimiter, Depends(get_login_limiter)]


def set_session_cookie(
    response: Response, token: str, expires_at: dt.datetime, settings: Settings
) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        expires=expires_at,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", secure=settings.secure_cookies, httponly=True, samesite="lax"
    )


async def get_context(request: Request, response: Response) -> RequestContext:
    """The signed-in user's context, or 401. Also checks project membership (0004, A9)."""
    settings = _settings(request)
    store = get_platform_store(request)
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise UnauthorizedError("not_signed_in", "Sign in first")
    digest = token_digest(token)
    session = await store.get_session(digest)
    now = utcnow()
    if session is None or session.expires_at <= now:
        raise UnauthorizedError("not_signed_in", "Sign in first")
    # The role and status are read again on every request, so a role change or a
    # disable applies on the user's very next request (0004, A4).
    user = await store.get_user(session.user_id)
    if user is None or user.status != "active":
        raise UnauthorizedError("not_signed_in", "Sign in first")

    if now - session.last_seen_at >= SLIDE_AT_MOST_EVERY:
        expires_at = now + dt.timedelta(days=settings.session_days)
        await store.extend_session(digest, now=now, expires_at=expires_at)
        set_session_cookie(response, token, expires_at, settings)

    path_project = request.path_params.get("project_id")
    project_id = request.headers.get("x-project-id") or path_project or NO_PROJECT
    if project_id != NO_PROJECT:
        await _check_project_access(store, user, project_id)

    ctx = RequestContext(
        tenant_id=user.tenant_id,
        user_id=user.id,
        project_id=project_id,
        role=user.role,
        capabilities=capabilities_for(user.role),
    )
    ctx.check_project(path_project)
    request.state.user = user
    request.state.session_digest = digest
    structlog.contextvars.bind_contextvars(
        tenant_id=ctx.tenant_id, project_id=ctx.project_id, user_id=ctx.user_id
    )
    return ctx


async def _check_project_access(store: PlatformStore, user: UserRecord, project_id: str) -> None:
    if bypasses_membership(user.role):
        if await store.get_project(user.tenant_id, project_id) is None:
            raise NotFoundError("project_not_found", "No such project")
        return
    if not await store.is_member(project_id, user.id):
        raise ForbiddenError("not_a_member", "You are not a member of this project")


ContextDep = Annotated[RequestContext, Depends(get_context)]


def current_user(request: Request) -> UserRecord:
    """The user `get_context` loaded for this request. Use after `ContextDep`."""
    user: UserRecord = request.state.user
    return user


def require(capability: str) -> Callable[[RequestContext], Awaitable[None]]:
    """A route dependency: 403 `missing_capability` unless the user's role has it."""

    async def check(ctx: ContextDep) -> None:
        if capability not in ctx.capabilities:
            raise ForbiddenError("missing_capability", f"This call needs '{capability}'")

    return check


async def require_csrf_header(request: Request) -> None:
    """Every write needs `X-Requested-With: tp` (0004, A6)."""
    if request.method not in READ_METHODS and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise ForbiddenError("csrf", "Missing X-Requested-With header")
