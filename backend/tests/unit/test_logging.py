import json
import logging
import sys
from io import StringIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api.middleware import MAX_BODY_BYTES, REQUEST_ID_HEADER
from app.core.logging import JsonFormatter
from app.main import create_app
from tests.settings import make_settings


def format_error(error: Exception) -> dict[str, str]:
    try:
        raise error
    except Exception:
        record = logging.LogRecord("app", logging.ERROR, "", 0, "failed", None, sys.exc_info())
    line: dict[str, str] = json.loads(JsonFormatter().format(record))
    return line


def test_database_errors_are_logged_without_the_data_in_them() -> None:
    error = IntegrityError("INSERT", {"email": "asha@example.com"}, Exception("asha@example.com"))
    line = format_error(error)
    assert "IntegrityError: (message hidden)" in line["error"]
    assert "test_logging.py" in line["error"]
    assert "asha" not in json.dumps(line)


def test_other_errors_keep_their_message_and_cause() -> None:
    error = RuntimeError("outer")
    error.__cause__ = ValueError("inner")
    line = format_error(error)
    assert "RuntimeError: outer" in line["error"]
    assert "ValueError: inner" in line["error"]


@pytest.fixture
def app_client() -> TestClient:
    app = create_app(make_settings())

    @app.get("/boom/{item}")
    def boom(item: str) -> None:
        raise RuntimeError("internal detail")

    return TestClient(app)


@pytest.fixture
def output(app_client: TestClient) -> StringIO:
    """Everything the app logs."""
    stream = StringIO()
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.StreamHandler) and isinstance(
            handler.formatter, JsonFormatter
        ):
            handler.setStream(stream)
    return stream


def lines(output: StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.getvalue().splitlines()]


def test_each_request_is_logged_once_with_its_id_and_pattern(
    app_client: TestClient, output: StringIO
) -> None:
    response = app_client.get(
        "/api/v1/admin/users?email=asha@example.com", headers={REQUEST_ID_HEADER: "chosen-outside"}
    )
    assert response.status_code == 401
    assert "asha" not in output.getvalue()
    assert "chosen-outside" not in output.getvalue()
    (line,) = lines(output)
    assert line["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert (line["method"], line["status"]) == ("GET", 401)
    assert line["route"] == "/api/v1/admin/users"
    assert line["duration_ms"] >= 0

    app_client.get("/api/v1/venues/not-an-id")
    app_client.get("/someone@example.com")
    routes = [line["route"] for line in lines(output)[1:]]
    assert routes == ["/api/v1/venues/{venue_id}", "unmatched"]


def test_unexpected_errors_are_logged_but_not_shown(
    app_client: TestClient, output: StringIO
) -> None:
    response = app_client.get("/boom/secret-item")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "internal detail" not in response.text

    error, request = lines(output)
    assert "RuntimeError: internal detail" in str(error["error"])
    assert (request["route"], request["status"]) == ("/boom/{item}", 500)
    assert error["request_id"] == request["request_id"] == response.headers[REQUEST_ID_HEADER]


def test_successful_health_checks_do_not_fill_the_logs(
    app_client: TestClient, output: StringIO
) -> None:
    assert app_client.get("/api/v1/health").status_code == 200
    assert lines(output) == []
    assert app_client.get("/api/v1/health/ready").status_code == 503
    assert lines(output)[-1]["status"] == 503


@pytest.mark.parametrize("deployed", [False, True])
def test_every_answer_has_safe_headers(deployed: bool) -> None:
    app = create_app(make_settings(app_env="deployed" if deployed else "local"))
    headers = TestClient(app).get("/nowhere").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"
    assert ("Strict-Transport-Security" in headers) is deployed


def test_huge_requests_are_refused_before_they_are_read(app_client: TestClient) -> None:
    response = app_client.post(
        "/api/v1/auth/login",
        content=b"x" * (MAX_BODY_BYTES + 1),
        headers={"Content-Type": "application/json", "X-SlotFlow-Request": "1"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
