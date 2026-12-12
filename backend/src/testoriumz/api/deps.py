"""Request dependencies every route uses: `ContextDep`, `SessionDep`, `SettingsDep`.

`get_context` reads the session (decision 0004). It lives in `platform/context.py`, next
to the sign-in code; it is re-exported here so routes import it from one place.
"""

from typing import Annotated

from fastapi import Depends, Request

from testoriumz.config import Settings
from testoriumz.db.session import SessionDep
from testoriumz.platform.context import ContextDep, get_context

__all__ = ["ContextDep", "SessionDep", "SettingsDep", "get_context", "get_settings"]


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
