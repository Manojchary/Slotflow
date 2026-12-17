"""Integration tests use their own database and never touch development data."""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.infrastructure.database import build_engine

TEST_DATABASE = "slotflow_test"


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Settings for a freshly created, empty test database."""
    server_url = make_url(os.environ["DATABASE_URL"])
    admin = create_engine(server_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))
    admin.dispose()

    test_url = server_url.set(database=TEST_DATABASE)
    monkeypatch.setenv("DATABASE_URL", test_url.render_as_string(hide_password=False))
    return Settings()


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    engine = build_engine(settings)
    yield engine
    engine.dispose()
