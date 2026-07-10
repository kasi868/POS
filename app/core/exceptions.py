"""Domain exceptions and HTTP error response helpers."""
import logging
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.status import HTTP_500_INTERNAL_SERVER_ERROR

logger = logging.getLogger("pos_api.errors")


class AppError(Exception):
    """Base application error."""

    status_code = 400
    detail = "Bad request"

    def __init__(self, detail: str | None = None):
        if detail:
            self.detail = detail
        super().__init__(self.detail)


class NotFoundError(AppError):
    status_code = 404
    detail = "Resource not found"


class ConflictError(AppError):
    status_code = 409
    detail = "Resource conflict"


class ForbiddenError(AppError):
    status_code = 403
    detail = "Not permitted"


class UnauthorizedError(AppError):
    status_code = 401
    detail = "Authentication required"


class ValidationError(AppError):
    status_code = 422
    detail = "Validation failed"


class BusinessRuleError(AppError):
    status_code = 400
    detail = "Business rule violation"


def error_content(
    *,
    message: str,
    error: str,
    details: dict[str, Any] | list[Any] | None = None,
) -> dict[str, Any]:
    return {
        "success": False,
        "message": message,
        "error": error,
        "details": details or {},
    }


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_content(
            message=exc.detail,
            error=exc.__class__.__name__,
        ),
    )


async def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=error_content(
            message="Validation failed",
            error="RequestValidationError",
            details=exc.errors(),
        ),
    )


async def http_error_handler(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_content(
            message=str(exc.detail),
            error="HTTPException",
        ),
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception while processing %s", request.url.path)
    return JSONResponse(
        status_code=HTTP_500_INTERNAL_SERVER_ERROR,
        content=error_content(
            message="Internal server error",
            error="InternalServerError",
        ),
    )
