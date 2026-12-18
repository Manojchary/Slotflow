"""The API documentation must say what each operation needs and how it can fail."""

from typing import Any

import pytest

from app.main import create_app
from tests.settings import make_settings

SCHEMA = create_app(make_settings()).openapi()
OPERATIONS = [
    pytest.param(path, method, operation, id=f"{method.upper()} {path}")
    for path, methods in SCHEMA["paths"].items()
    for method, operation in methods.items()
]
PUBLIC = {
    "/api/v1/auth/register",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/timezones",
    "/api/v1/venues",
    "/api/v1/venues/{venue_id}",
    "/api/v1/resources/{resource_id}",
    "/api/v1/resources/{resource_id}/availability",
    "/api/v1/payments/webhooks/razorpay",
    "/api/v1/health",
    "/api/v1/health/ready",
}


@pytest.mark.parametrize(("path", "method", "operation"), OPERATIONS)
def test_login_requirement_is_documented(path: str, method: str, operation: dict[str, Any]) -> None:
    """Also fails when a new endpoint forgets the login check without being listed as public."""
    needs_login = "security" in operation
    assert needs_login is (path not in PUBLIC)
    if needs_login:
        assert "401" in operation["responses"]
    if "{" in path:
        assert "404" in operation["responses"]


def test_tags_are_described() -> None:
    used = {tag for param in OPERATIONS for tag in param.values[2]["tags"]}  # type: ignore[index]
    assert used == {tag["name"] for tag in SCHEMA["tags"]}
