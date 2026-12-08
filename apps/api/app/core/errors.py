"""RFC 9457 problem+json error responses."""

import logging
import traceback
from http import HTTPStatus
from typing import Any

import psycopg
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"

_log = logging.getLogger("app.errors")


class Problem(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None
    errors: list[dict[str, Any]] | None = None


def problem_response(
    status: int,
    detail: str | None = None,
    *,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Error"
    problem = Problem(title=title, status=status, detail=detail, errors=errors)
    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=status,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def problem_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses`` entries documenting problem+json errors."""
    return {
        status: {"model": Problem, "description": HTTPStatus(status).phrase}
        for status in statuses
    }


async def _http_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    detail = exc.detail if isinstance(exc.detail, str) else None
    return problem_response(
        exc.status_code, detail, headers=dict(exc.headers) if exc.headers else None
    )


async def _validation_exception_handler(
    _request: Request, exc: Exception
) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # Never echo submitted values back (they may contain passwords).
    errors = [
        {k: v for k, v in err.items() if k in {"type", "loc", "msg"}}
        for err in exc.errors()
    ]
    return problem_response(
        422, "Request validation failed.", errors=jsonable_encoder(errors)
    )


def describe_db_error(exc: BaseException) -> str:
    """Log-safe summary of a database error: classes, SQLSTATE and the names of
    the constraint/table involved, never the driver message (its DETAIL may
    quote row values such as emails or profile content) nor bound values."""
    orig = getattr(exc, "orig", None) or exc
    diag = getattr(orig, "diag", None)
    parts = [type(exc).__name__]
    if orig is not exc:
        parts.append(f"({type(orig).__name__})")
    for label, value in (
        ("sqlstate", getattr(orig, "sqlstate", None)),
        ("table", getattr(diag, "table_name", None)),
        ("constraint", getattr(diag, "constraint_name", None)),
    ):
        if value:
            parts.append(f" {label}={value}")
    return "".join(parts)


def _is_db_error(exc: BaseException | None) -> bool:
    return isinstance(exc, (SQLAlchemyError, psycopg.Error))


def _stack_only(exc: BaseException) -> str:
    return "Stack (messages redacted):\n" + "".join(
        traceback.format_tb(exc.__traceback__)
    )


class RedactDatabaseErrorsFilter(logging.Filter):
    """Strips database exception messages from log records (``log.exception``
    in background jobs), keeping the code stack and a safe summary."""

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if record.exc_info else None
        if exc is not None and _is_db_error(exc):
            record.msg = f"{record.getMessage()} [{describe_db_error(exc)}]"
            record.args = None
            record.exc_info = None
            record.exc_text = None
            record.stack_info = _stack_only(exc)
        return True


_REDACTION_FILTER = RedactDatabaseErrorsFilter()


def install_log_redaction() -> None:
    """Attach the filter to the application's loggers and uvicorn's error log."""
    names = ["app", "uvicorn.error"] + [
        name for name in logging.root.manager.loggerDict if name.startswith("app.")
    ]
    for name in names:
        logger = logging.getLogger(name)
        if _REDACTION_FILTER not in logger.filters:
            logger.addFilter(_REDACTION_FILTER)


async def _db_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    _log.error(
        "Database error on %s %s: %s\n%s",
        request.method,
        request.url.path,
        describe_db_error(exc),
        _stack_only(exc),
    )
    return problem_response(500, "Internal server error.")


def install_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(SQLAlchemyError, _db_exception_handler)
    app.add_exception_handler(psycopg.Error, _db_exception_handler)
    install_log_redaction()
