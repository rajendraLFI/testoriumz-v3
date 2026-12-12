"""Error classes. The API layer turns each into an HTTP answer with its status."""

from typing import Any


class AppError(Exception):
    status = 500

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class InvalidInputError(AppError):
    status = 422


class UnauthorizedError(AppError):
    status = 401


class ForbiddenError(AppError):
    status = 403


class NotFoundError(AppError):
    status = 404


class ConflictError(AppError):
    status = 409


class PayloadTooLargeError(AppError):
    status = 413


class UnsupportedMediaError(AppError):
    status = 415


class DependencyUnavailableError(AppError):
    status = 503


class TooManyRequestsError(AppError):
    status = 429


class NotImplementedYetError(AppError):
    """A route that exists so its guards can be tested, but whose work comes in a later
    stage (e.g. starting a run before V4)."""

    status = 501
