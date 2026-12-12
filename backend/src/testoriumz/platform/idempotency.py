"""Idempotency keys (Task 1.6, R1.8): a write sent twice with the same `Idempotency-Key`
makes one change.

- First time: the key is **claimed** before the route runs, then the answer is stored.
- Same key, same body: the stored answer comes back (`Idempotent-Replayed: true`) and
  nothing is written again.
- Same key, a different body or route: 422 `idempotency_key_reused`.
- Same key while the first request is still running (a double click): 409
  `request_in_progress`. Claiming first is what makes a double click create one item.
- A first request that fails with 5xx frees its key, so the retry can run.

Keys belong to the signed-in user and are kept for 24 hours (the daily clean-up).
This runs as middleware, so every write accepts a key without each route opting in.
Requests without a valid session pass through untouched; the route answers 401.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Any, Literal

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from testoriumz.api.errors import problem_response
from testoriumz.platform.context import CSRF_HEADER, CSRF_VALUE, SESSION_COOKIE
from testoriumz.platform.store import IdempotencyRecord, PlatformStore
from testoriumz.platform.tokens import token_digest

HEADER = "idempotency-key"
REPLAYED_HEADER = "Idempotent-Replayed"
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
MAX_KEY_LENGTH = 200
MAX_BODY_BYTES = 1024 * 1024
KEEP_FOR = dt.timedelta(hours=24)


def body_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def replay_decision(
    *, stored_hash: str | None, new_hash: str
) -> Literal["new", "replay", "conflict"]:
    if stored_hash is None:
        return "new"
    return "replay" if stored_hash == new_hash else "conflict"


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in WRITE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        key = headers.get(HEADER)
        # Without the CSRF header the route refuses the request anyway (403 csrf).
        if key is None or headers.get(CSRF_HEADER) != CSRF_VALUE:
            await self.app(scope, receive, send)
            return
        if not 1 <= len(key) <= MAX_KEY_LENGTH:
            await problem_response(
                422, "invalid_idempotency_key", f"Use 1 to {MAX_KEY_LENGTH} characters"
            )(scope, receive, send)
            return

        store: PlatformStore = scope["app"].state.platform_store
        user_id = await _signed_in_user(store, Request(scope))
        if user_id is None:
            await self.app(scope, receive, send)
            return

        body = await _read_body(receive)
        if body is None:
            await problem_response(
                413, "payload_too_large", "This request is too large to repeat safely"
            )(scope, receive, send)
            return

        method, path = scope["method"], scope["path"]
        new_hash = body_hash(body)
        existing = await store.claim_idempotency_key(
            user_id=user_id, key=key, method=method, path=path, body_hash=new_hash, now=_utcnow()
        )
        if existing is not None:
            await _answer_existing(existing, method, path, new_hash)(scope, receive, send)
            return
        await self._run_and_remember(scope, _replay_body(body, receive), send, store, user_id, key)

    async def _run_and_remember(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        store: PlatformStore,
        user_id: str,
        key: str,
    ) -> None:
        status = 500
        chunks: list[bytes] = []

        async def capture(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, receive, capture)
        except BaseException:
            await store.release_idempotency_key(user_id, key)
            raise
        stored = _stored_body(b"".join(chunks))
        if status >= 500 or stored is _NOT_JSON:
            # A failed request frees its key, so a retry can run.
            await store.release_idempotency_key(user_id, key)
            return
        await store.finish_idempotency_key(user_id, key, status_code=status, response=stored)


_NOT_JSON = object()


def _stored_body(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return _NOT_JSON


def _answer_existing(
    existing: IdempotencyRecord, method: str, path: str, new_hash: str
) -> Response:
    same_route = (existing.method, existing.path) == (method, path)
    decision = replay_decision(stored_hash=existing.body_hash, new_hash=new_hash)
    if not same_route or decision == "conflict":
        return problem_response(
            422,
            "idempotency_key_reused",
            "This Idempotency-Key was already used for a different request",
        )
    if existing.status_code is None:
        return problem_response(
            409, "request_in_progress", "The first request with this key is still running"
        )
    headers = {REPLAYED_HEADER: "true"}
    if existing.response is None:
        return Response(status_code=existing.status_code, headers=headers)
    return JSONResponse(existing.response, status_code=existing.status_code, headers=headers)


async def _signed_in_user(store: PlatformStore, request: Request) -> str | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    session = await store.get_session(token_digest(token))
    if session is None or session.expires_at <= _utcnow():
        return None
    return session.user_id


async def _read_body(receive: Receive) -> bytes | None:
    """The whole body, or None when it is larger than MAX_BODY_BYTES."""
    chunks: list[bytes] = []
    size = 0
    while True:
        message = await receive()
        if message["type"] != "http.request":
            break
        chunk = message.get("body", b"")
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


def _replay_body(body: bytes, receive: Receive) -> Receive:
    """A `receive` that gives the route the body already read, then the real stream."""
    sent = False

    async def replay() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replay
