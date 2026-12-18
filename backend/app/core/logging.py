"""One JSON object per log line, with the request that caused it.

Never log request bodies, query strings, cookies or tokens. They hold passwords and emails.
"""

import json
import logging
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime

import psycopg
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

# Added to every line written while handling one request or task. The dictionary is shared with
# the threads that work on the request, so `add_to_log_context` reaches later lines everywhere.
log_context: ContextVar[dict[str, object] | None] = ContextVar("log_context", default=None)

# The messages of these can contain customers' data, such as the email in a duplicate key.
_PRIVATE_ERRORS = (SQLAlchemyError, psycopg.Error, ValidationError)


def add_to_log_context(**values: object) -> None:
    context = log_context.get()
    if context is not None:
        context.update(values)


def _describe_error(error: BaseException) -> str:
    """The traceback of an error and its causes, without messages that can hold private data."""
    parts = []
    current: BaseException | None = error
    while current is not None:
        message = "(message hidden)" if isinstance(current, _PRIVATE_ERRORS) else str(current)
        if isinstance(current, psycopg.Error):
            message += f" sqlstate={current.sqlstate} constraint={current.diag.constraint_name}"
        frames = "".join(traceback.format_tb(current.__traceback__))
        parts.append(f"{frames}{type(current).__name__}: {message}")
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
    return "\nCaused by:\n".join(parts)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **(log_context.get() or {}),
            **getattr(record, "fields", {}),
        }
        if record.exc_info and record.exc_info[1]:
            line["error"] = _describe_error(record.exc_info[1])
        return json.dumps(line, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # Uvicorn sets up its own format before it loads the app.
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    # The middleware logs each request instead. Uvicorn would include the query string.
    logging.getLogger("uvicorn.access").disabled = True
    # Would log the address of every call to the payment provider.
    logging.getLogger("httpx").setLevel(logging.WARNING)
