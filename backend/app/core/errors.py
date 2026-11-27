"""Unified domain errors and FastAPI error response formatting."""

from typing import Any


class AppError(Exception):
    """Base error mapped to consistent HTTP JSON responses."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class AuthenticationError(AppError):
    status_code = 401
    code = "AUTHENTICATION_FAILED"


class AuthorizationError(AppError):
    status_code = 403
    code = "FORBIDDEN"


class TenantIsolationError(AppError):
    status_code = 403
    code = "TENANT_ACCESS_DENIED"


class NotFoundError(AppError):
    status_code = 404
    code = "RESOURCE_NOT_FOUND"


class ConflictError(AppError):
    status_code = 409
    code = "CONFLICT"


class ValidationDomainError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"


class DatabaseUnavailableError(AppError):
    status_code = 503
    code = "DATABASE_UNAVAILABLE"


def error_response_body(
    *,
    code: str,
    message: str,
    request_id: str,
    details: Any = None,
) -> dict[str, Any]:
    """Build standard API error envelope."""
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
            "details": details,
        }
    }
