"""Error descriptions for the API documentation."""

from typing import Any

from app.core.errors import ErrorResponse

Responses = dict[int | str, dict[str, Any]]


def _error(description: str) -> dict[str, Any]:
    return {"model": ErrorResponse, "description": description}


BAD_INPUT: Responses = {400: _error("Malformed request"), 422: _error("Value not valid")}
NOT_FOUND: Responses = {404: _error("Not found, or not visible to customers")}
CONFLICT: Responses = {409: _error("Not possible in the current state")}
UNAVAILABLE: Responses = {503: _error("Payments are not set up, or the provider is down")}
BAD_SIGNATURE: Responses = {401: _error("Signature not valid")}
TOO_MANY: Responses = {429: _error("Too many attempts. `Retry-After` says when to try again.")}
CSRF: Responses = {403: _error("CSRF header missing")}
NOT_LOGGED_IN: Responses = {401: _error("Not logged in")}
ADMIN_ONLY: Responses = {**NOT_LOGGED_IN, 403: _error("Not an administrator")}
OWNER_ONLY: Responses = {
    **NOT_LOGGED_IN,
    403: _error("Not the owner of this venue, or the CSRF header is missing"),
}
