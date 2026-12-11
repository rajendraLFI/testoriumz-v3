"""Request dependencies every route uses: `ContextDep`, `SessionDep`, `SettingsDep`."""

from typing import Annotated

import structlog
from fastapi import Depends, Request

from testoriumz.api.context import RequestContext
from testoriumz.config import Settings
from testoriumz.db.session import SessionDep
from testoriumz.errors import UnauthorizedError

__all__ = ["ContextDep", "SessionDep", "SettingsDep", "get_context", "get_settings"]


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_context(request: Request) -> RequestContext:
    """V0: there are no logins yet. With TZ_DEV_AUTH (local and test only) every request
    gets a fixed admin context; otherwise it is refused. V1 Task 1.4 replaces this body
    with `platform.context.context_from_session(request)`."""
    settings = get_settings(request)
    if not settings.dev_auth:
        raise UnauthorizedError("not_signed_in", "Sign in first")
    path_project = request.path_params.get("project_id")
    project_id = request.headers.get("x-project-id") or path_project or "none"
    ctx = RequestContext(
        tenant_id="dev",
        user_id="dev",
        project_id=project_id,
        role="admin",
        capabilities=frozenset(),
    )
    ctx.check_project(path_project)
    structlog.contextvars.bind_contextvars(tenant_id=ctx.tenant_id, project_id=ctx.project_id)
    return ctx


ContextDep = Annotated[RequestContext, Depends(get_context)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
