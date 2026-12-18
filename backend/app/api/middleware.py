"""What happens around every request: an id, a log line, safe headers and a size limit."""

import logging
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response
from app.core.logging import log_context

logger = logging.getLogger("slotflow.request")

REQUEST_ID_HEADER = "X-Request-ID"
MAX_BODY_BYTES = 256 * 1024
# The usual code for a client that left before the answer. It is only logged, never sent.
CLIENT_LEFT = 499


class RequestMiddleware:
    """The id is always made here, so nobody outside can write into the logs with it."""

    def __init__(self, app: ASGIApp, *, https_only: bool) -> None:
        self._app = app
        self._headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
        if https_only:
            self._headers["Strict-Transport-Security"] = "max-age=31536000"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        started_at = perf_counter()
        request_id = uuid4().hex
        token = log_context.set({"request_id": request_id})
        status: int | None = None
        received = 0

        async def receive_limited() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(413, "The request is too large.")
            return message

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message).update(
                    {**self._headers, REQUEST_ID_HEADER: request_id}
                )
            await send(message)

        try:
            await self._app(scope, receive_limited, send_with_headers)
        except ClientDisconnect:
            status = CLIENT_LEFT
        except Exception as exc:
            logger.error("Unhandled error", exc_info=exc)
            if status is not None:
                # Part of the answer is already sent, so only the server can end it.
                raise
            response = error_response(
                500, "internal_error", "Something went wrong. Please try again."
            )
            await response(scope, receive, send_with_headers)
        finally:
            self._log(scope, status, perf_counter() - started_at)
            log_context.reset(token)

    def _log(self, scope: Scope, status: int | None, seconds: float) -> None:
        route = _route_pattern(scope)
        is_probe = route.endswith(("/health", "/health/ready")) and status == 200
        logger.log(
            logging.DEBUG if is_probe else logging.INFO,
            "Request finished",
            extra={
                "fields": {
                    "method": scope["method"],
                    "route": route,
                    "status": status,
                    "duration_ms": round(seconds * 1000, 1),
                }
            },
        )


def _route_pattern(scope: Scope) -> str:
    """The address with names instead of ids, so that requests can be grouped by it."""
    if "route" not in scope:
        # Anything can be in an unknown address, so leave it out.
        return "unmatched"
    names = {str(value): f"{{{name}}}" for name, value in scope["path_params"].items()}
    path: str = scope["path"]
    return "/".join(names.get(part, part) for part in path.split("/"))
