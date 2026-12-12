"""Every error answer is a problem-details body (RFC 9457; Task 1.6, R1.10):

    {"type": "urn:testoriumz:problem:<code>", "title": "<HTTP reason>", "status": 403,
     "detail": "<a sentence for people>", "code": "<code>", "details": {...}}

`code` is the stable, machine-readable part; `detail` is for people and may change.
Unexpected errors are handled by the correlation-id middleware, so their answer also
carries the correlation id.
"""

from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from testoriumz.errors import AppError

PROBLEM_MEDIA_TYPE = "application/problem+json"

_HTTP_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
    415: "unsupported_media_type",
}


def problem_body(
    status: int, code: str, detail: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Error"
    return {
        "type": f"urn:testoriumz:problem:{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "code": code,
        "details": details or {},
    }


def problem_response(
    status: int,
    code: str,
    detail: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        problem_body(status, code, detail, details),
        status_code=status,
        headers=headers,
        media_type=PROBLEM_MEDIA_TYPE,
    )


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    error = cast(AppError, exc)
    return problem_response(error.status, error.code, error.message, error.details)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    invalid = cast(RequestValidationError, exc)
    # Location, message and type only: the rejected input itself is never echoed back.
    errors = [
        {"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in invalid.errors()
    ]
    return problem_response(422, "invalid_input", "The request is not valid", {"errors": errors})


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    http = cast(HTTPException, exc)
    code = _HTTP_CODES.get(http.status_code, "http_error")
    return problem_response(
        http.status_code, code, str(http.detail), headers=dict(http.headers or {})
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(HTTPException, _http_error)
