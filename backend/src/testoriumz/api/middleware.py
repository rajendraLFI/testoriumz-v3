"""Correlation id on every request and response, one log line per request, and a safe 500."""

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from testoriumz.api.errors import error_body
from testoriumz.logging_config import correlation_id_var

log = structlog.get_logger(__name__)

HEADER = "X-Correlation-Id"
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")


class CorrelationIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        sent = Headers(scope=scope).get(HEADER)
        correlation_id = sent if sent and _SAFE_ID.fullmatch(sent) else uuid.uuid4().hex
        token = correlation_id_var.set(correlation_id)
        structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                MutableHeaders(scope=message)[HEADER] = correlation_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            status = 500
            log.exception("unhandled_error", correlation_id=correlation_id, path=scope["path"])
            if not response_started:
                response = JSONResponse(
                    error_body("internal_error", "Something went wrong on our side"),
                    status_code=500,
                    headers={HEADER: correlation_id},
                )
                await response(scope, receive, send)
        finally:
            log.info(
                "request",
                correlation_id=correlation_id,
                method=scope["method"],
                path=scope["path"],
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
            structlog.contextvars.unbind_contextvars("correlation_id")
            correlation_id_var.reset(token)
