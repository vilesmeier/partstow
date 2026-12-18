"""Application errors that are converted into the standard API error envelope."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = headers or {}


class UnauthorizedError(AppError):
    def __init__(
        self, code: str = "unauthorized", message: str = "Authentication required"
    ) -> None:
        super().__init__(code, message, status_code=401)


class ForbiddenError(AppError):
    def __init__(
        self, code: str = "forbidden", message: str = "Permission denied", details: Any = None
    ) -> None:
        super().__init__(code, message, status_code=403, details=details)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found", code: str = "not_found") -> None:
        super().__init__(code, message, status_code=404)


class ConflictError(AppError):
    def __init__(
        self, code: str, message: str, details: Any = None, status_code: int = 409
    ) -> None:
        super().__init__(code, message, status_code=status_code, details=details)


class DomainValidationError(AppError):
    def __init__(self, message: str, code: str = "validation_error", details: Any = None) -> None:
        super().__init__(code, message, status_code=422, details=details)


class TooManyRequestsError(AppError):
    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(
            "too_many_requests",
            message,
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            details={"retry_after": retry_after},
        )


class PayloadTooLargeError(AppError):
    def __init__(self, message: str = "Uploaded file is too large") -> None:
        super().__init__("payload_too_large", message, status_code=413)


class UnsupportedMediaTypeError(AppError):
    def __init__(self, message: str = "This file type cannot be previewed inline") -> None:
        super().__init__("preview_not_supported", message, status_code=415)


class ServiceUnavailableError(AppError):
    def __init__(
        self, message: str = "Service unavailable", code: str = "service_unavailable"
    ) -> None:
        super().__init__(code, message, status_code=503)


class RetryableTransaction(Exception):
    """Raised inside a Unit of Work when the operation should be retried."""
