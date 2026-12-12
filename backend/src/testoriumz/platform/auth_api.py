"""Register, sign in, sign out, change password, who am I (decision 0004, A1 to A5).

`public_router` holds the only routes open without a session (with `/health`).
"""

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, StringConstraints, field_validator

from testoriumz.config import Settings
from testoriumz.errors import (
    ForbiddenError,
    InvalidInputError,
    TooManyRequestsError,
    UnauthorizedError,
)
from testoriumz.platform.accounts import looks_like_email, normalize_email
from testoriumz.platform.capabilities import capabilities_for
from testoriumz.platform.context import (
    ContextDep,
    LoginLimiterDep,
    PlatformStoreDep,
    clear_session_cookie,
    current_user,
    set_session_cookie,
    utcnow,
)
from testoriumz.platform.login_limit import limit_key
from testoriumz.platform.passwords import (
    dummy_verify,
    hash_password,
    password_problems,
    verify_password,
)
from testoriumz.platform.store import UserRecord
from testoriumz.platform.tokens import new_token, token_digest

public_router = APIRouter(tags=["auth"])
router = APIRouter(tags=["auth"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# Long enough for any real password; the 12-to-256 rule is checked separately so its
# answer can name the problem (`weak_password`).
Password = Annotated[str, Field(max_length=1024)]


class RegisterIn(BaseModel):
    name: Name
    email: str
    password: Password

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        if not looks_like_email(value):
            raise ValueError("Enter a valid email address")
        return normalize_email(value)


class RegisterOut(BaseModel):
    status: str = "pending"


class LoginIn(BaseModel):
    email: Annotated[str, Field(max_length=1024)]
    password: Password


class PasswordIn(BaseModel):
    current_password: Password
    new_password: Password


class MeOut(BaseModel):
    id: str
    email: str
    name: str
    role: str
    capabilities: list[str]
    # Display text for every role, from Settings (decision 0004, A8). The web app shows
    # these instead of keeping its own list.
    role_labels: dict[str, str]

    @classmethod
    def of(cls, user: UserRecord, settings: Settings) -> MeOut:
        return cls(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            capabilities=sorted(capabilities_for(user.role)),
            role_labels=dict(settings.role_labels),
        )


def check_new_password(password: str) -> None:
    problems = password_problems(password)
    if problems:
        raise InvalidInputError("weak_password", "Use 12 to 256 characters", {"problems": problems})


async def hash_in_thread(password: str) -> str:
    """Hashing is slow on purpose; a worker thread keeps other requests moving (A2)."""
    return await asyncio.to_thread(hash_password, password)


def _wrong_credentials() -> UnauthorizedError:
    return UnauthorizedError("wrong_credentials", "Wrong email or password")


@public_router.post("/auth/register", status_code=202)
async def register(body: RegisterIn, request: Request, store: PlatformStoreDep) -> RegisterOut:
    """Creates a pending account. The answer is the same when the email is taken, so it
    does not reveal which emails have accounts (A1)."""
    check_new_password(body.password)
    settings: Settings = request.app.state.settings
    # Hash first, even when the email turns out to be taken: both paths take as long.
    hashed = await hash_in_thread(body.password)
    await store.add_user(
        tenant_id=settings.tenant_id,
        email=body.email,
        name=body.name,
        password_hash=hashed,
        role="user",
        status="pending",
        now=utcnow(),
    )
    return RegisterOut()


@public_router.post("/auth/login")
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    store: PlatformStoreDep,
    limiter: LoginLimiterDep,
) -> MeOut:
    settings: Settings = request.app.state.settings
    email = normalize_email(body.email)
    key = limit_key(email, request.client.host if request.client else "unknown")
    if await limiter.is_blocked(key):
        raise TooManyRequestsError(
            "too_many_attempts", "Too many failed sign-ins. Try again in a few minutes."
        )

    user = await store.find_user(settings.tenant_id, email)
    if user is None:
        await asyncio.to_thread(dummy_verify, body.password)
        await limiter.record_failure(key)
        raise _wrong_credentials()
    if not await asyncio.to_thread(verify_password, body.password, user.password_hash):
        await limiter.record_failure(key)
        raise _wrong_credentials()
    # The one exception to "same answer for everything": the right password on a pending
    # account. Its owner already knows it exists (A3).
    if user.status == "pending":
        raise ForbiddenError("awaiting_approval", "Your account is waiting for an admin")
    if user.status != "active":
        await limiter.record_failure(key)
        raise _wrong_credentials()

    await limiter.clear(key)
    token = new_token()
    now = utcnow()
    expires_at = now + dt.timedelta(days=settings.session_days)
    await store.add_session(
        user_id=user.id, token_digest=token_digest(token), now=now, expires_at=expires_at
    )
    set_session_cookie(response, token, expires_at, settings)
    return MeOut.of(user, settings)


@router.post("/auth/logout", status_code=204)
async def logout(ctx: ContextDep, request: Request, store: PlatformStoreDep) -> Response:
    await store.delete_session(request.state.session_digest)
    response = Response(status_code=204)
    clear_session_cookie(response, request.app.state.settings)
    return response


@router.post("/auth/password", status_code=204)
async def change_password(
    body: PasswordIn, ctx: ContextDep, request: Request, store: PlatformStoreDep
) -> Response:
    """Needs the current password. Ends the user's other sessions; this one stays (A2)."""
    user = current_user(request)
    if not await asyncio.to_thread(verify_password, body.current_password, user.password_hash):
        raise ForbiddenError("wrong_password", "The current password is wrong")
    check_new_password(body.new_password)
    await store.update_user(user.id, {"password_hash": await hash_in_thread(body.new_password)})
    await store.delete_user_sessions(user.id, keep_digest=request.state.session_digest)
    return Response(status_code=204)


@router.get("/me")
async def me(ctx: ContextDep, request: Request) -> MeOut:
    return MeOut.of(current_user(request), request.app.state.settings)
