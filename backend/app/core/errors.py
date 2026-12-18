"""Stable, safe error responses. Details are logged and never sent to the client."""

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.domain.errors import (
    AuthenticationError,
    ConflictError,
    DomainError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServiceUnavailableError,
)

logger = logging.getLogger(__name__)

STATUS_BY_ERROR: dict[type[DomainError], int] = {
    AuthenticationError: 401,
    PermissionDeniedError: 403,
    NotFoundError: 404,
    ConflictError: 409,
    InvalidInputError: 422,
    RateLimitedError: 429,
    ServiceUnavailableError: 503,
}

CODE_BY_STATUS = {404: "not_found", 405: "method_not_allowed", 413: "request_too_large"}


class FieldProblem(BaseModel):
    field: str
    message: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    fields: list[FieldProblem] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


def error_response(
    status_code: int, code: str, message: str, fields: list[FieldProblem] | None = None
) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, fields=fields))
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body, exclude_none=True))


def _is_malformed(error_type: str) -> bool:
    """True when the input has the wrong shape, rather than an unacceptable value."""
    return error_type in {"missing", "json_invalid", "extra_forbidden"} or error_type.endswith(
        ("_type", "_parsing")
    )


async def handle_invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    problems = exc.errors()
    # Pydantic also reports the rejected input. Leave it out: it may hold a password.
    fields = [
        FieldProblem(
            field=".".join(str(part) for part in problem["loc"][1:]) or str(problem["loc"][0]),
            message=problem["msg"],
        )
        for problem in problems
    ]
    if any(_is_malformed(problem["type"]) for problem in problems):
        return error_response(400, "malformed_request", "The request is malformed.", fields)
    return error_response(422, "invalid_input", "Some values are not valid.", fields)


async def handle_domain_error(_: Request, exc: DomainError) -> JSONResponse:
    response = error_response(STATUS_BY_ERROR[type(exc)], exc.code, exc.message)
    if isinstance(exc, RateLimitedError):
        response.headers["Retry-After"] = str(exc.retry_after_seconds)
    return response


async def handle_http_error(_: Request, exc: HTTPException) -> JSONResponse:
    response = error_response(
        exc.status_code, CODE_BY_STATUS.get(exc.status_code, "request_failed"), str(exc.detail)
    )
    response.headers.update(exc.headers or {})
    return response


async def handle_database_outage(_: Request, exc: Exception) -> JSONResponse:
    """Lost connections, timeouts and deadlocks. Trying again can help."""
    logger.error("The database did not finish the work", exc_info=exc)
    return error_response(
        503, "temporarily_unavailable", "SlotFlow is busy right now. Please try again."
    )


def register_error_handlers(app: FastAPI) -> None:
    """Anything else that goes wrong is handled by the request middleware."""
    app.exception_handler(RequestValidationError)(handle_invalid_request)
    app.exception_handler(DomainError)(handle_domain_error)
    app.exception_handler(HTTPException)(handle_http_error)
    for error in (OperationalError, InterfaceError, PoolTimeoutError):
        app.exception_handler(error)(handle_database_outage)
