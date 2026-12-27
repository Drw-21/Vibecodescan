"""One error format for the whole API (RFC 9457 "problem details")."""

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

log = structlog.get_logger(__name__)

# SQLSTATE raised by our own database triggers (see migrations/helpers.py).
BUSINESS_RULE_SQLSTATE = "BO001"
RETRYABLE_SQLSTATES = {"40001", "40P01", "55P03", "57014"}


class AppError(Exception):
    """An expected problem that the user can understand and act on."""

    status = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.details = details


class NotAuthenticated(AppError):
    status = 401
    code = "not_authenticated"


class Forbidden(AppError):
    status = 403
    code = "forbidden"


class NotFound(AppError):
    status = 404
    code = "not_found"


class Conflict(AppError):
    status = 409
    code = "conflict"


class RuleViolation(AppError):
    status = 422
    code = "rule_violation"


class TooManyRequests(AppError):
    status = 429
    code = "too_many_requests"


class Unavailable(AppError):
    status = 503
    code = "temporarily_unavailable"


def problem(
    request: Request, status: int, code: str, message: str, details: Any = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"urn:businessos:error:{code}",
        "title": message,
        "status": status,
        "code": code,
        "request_id": getattr(request.state, "request_id", None),
    }
    if details:
        body["details"] = details
    headers = {"Retry-After": "2"} if status in {429, 503} else None
    return JSONResponse(body, status, headers, media_type="application/problem+json")


def _database_problem(request: Request, error: DBAPIError) -> JSONResponse:
    sqlstate = getattr(error.orig, "sqlstate", None)
    if sqlstate == BUSINESS_RULE_SQLSTATE:
        diagnostic = getattr(error.orig, "diag", None)
        message = getattr(diagnostic, "message_primary", None) or "This change is not allowed."
        return problem(request, 422, "rule_violation", message)
    if sqlstate in RETRYABLE_SQLSTATES:
        log.warning("database_contention", sqlstate=sqlstate)
        return problem(request, 503, "busy", "The system is busy. Please try again.")
    if isinstance(error, IntegrityError):
        constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        log.info("integrity_conflict", constraint=constraint, sqlstate=sqlstate)
        if sqlstate == "23505":
            return problem(request, 409, "duplicate", "A record with these details already exists.")
        if sqlstate == "23503":
            return problem(request, 422, "invalid_reference", "A linked record was not found.")
        return problem(request, 422, "invalid_data", "The details are not valid.")
    if isinstance(error, OperationalError) or error.connection_invalidated:
        log.error("database_unavailable", error=type(error.orig).__name__)
        return problem(
            request, 503, "temporarily_unavailable", "The database is unavailable. Try again soon."
        )
    log.exception("database_error", sqlstate=sqlstate)
    return problem(request, 500, "internal_error", "Something went wrong. It has been logged.")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
        return problem(request, error.status, error.code, error.message, error.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, error: RequestValidationError) -> JSONResponse:
        fields = [
            {
                "field": ".".join(str(part) for part in item["loc"] if part != "body"),
                "message": item["msg"].removeprefix("Value error, "),
            }
            for item in error.errors()
        ]
        return problem(
            request, 422, "invalid_input", "Please check the highlighted fields.", fields
        )

    @app.exception_handler(HTTPException)
    async def handle_http(request: Request, error: HTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(error.status_code, "http_error")
        return problem(request, error.status_code, code, str(error.detail))

    @app.exception_handler(DBAPIError)
    async def handle_database(request: Request, error: DBAPIError) -> JSONResponse:
        return _database_problem(request, error)

    @app.exception_handler(PoolTimeoutError)
    async def handle_pool(request: Request, error: PoolTimeoutError) -> JSONResponse:
        log.error("database_pool_exhausted")
        return problem(request, 503, "busy", "The system is busy. Please try again.")

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, error: Exception) -> JSONResponse:
        log.exception("unhandled_error", error=type(error).__name__)
        return problem(request, 500, "internal_error", "Something went wrong. It has been logged.")
