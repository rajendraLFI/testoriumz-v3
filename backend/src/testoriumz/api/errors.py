"""Every error answer has one shape: {"error": {"code", "message", "details"}}.

V1 Task 1.6 turns this into problem details. Unexpected errors are handled by the
correlation-id middleware, so their answer also carries the correlation id.
"""

from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from testoriumz.errors import AppError

_HTTP_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
    415: "unsupported_media_type",
}


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    error = cast(AppError, exc)
    body = error_body(error.code, error.message, error.details)
    return JSONResponse(body, status_code=error.status)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    invalid = cast(RequestValidationError, exc)
    # Location, message and type only: the rejected input itself is never echoed back.
    errors = [
        {"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in invalid.errors()
    ]
    body = error_body("invalid_input", "The request is not valid", {"errors": errors})
    return JSONResponse(body, status_code=422)


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    http = cast(HTTPException, exc)
    code = _HTTP_CODES.get(http.status_code, "http_error")
    return JSONResponse(
        error_body(code, str(http.detail)), status_code=http.status_code, headers=http.headers
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(HTTPException, _http_error)
