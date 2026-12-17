import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.settings import make_settings


@pytest.fixture
def client_without_database() -> TestClient:
    return TestClient(create_app(make_settings()))


def test_health_does_not_need_the_database(client_without_database: TestClient) -> None:
    response = client_without_database.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_a_database_outage_safely(client_without_database: TestClient) -> None:
    response = client_without_database.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}
