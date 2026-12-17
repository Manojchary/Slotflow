import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def client_without_database(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    # Port 1 refuses connections, which stands in for a database outage.
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://someone:s3cret@127.0.0.1:1/app")
    return TestClient(create_app(Settings()))


def test_health_does_not_need_the_database(client_without_database: TestClient) -> None:
    response = client_without_database.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_a_database_outage_safely(client_without_database: TestClient) -> None:
    response = client_without_database.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}
