"""Integration tests use their own databases and never touch development data."""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from redis import Redis
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.api.deps import ACCESS_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.core.security import create_access_token
from app.domain.users import Role
from app.infrastructure.database import build_engine, build_session_factory
from app.infrastructure.models import User
from app.main import create_app
from tests.settings import make_settings

# Development uses database 0.
TEST_REDIS_DATABASE = 15
ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


def recreate_database(name: str) -> str:
    """Create an empty database and return its URL."""
    server_url = make_url(os.environ["DATABASE_URL"])
    admin = create_engine(server_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {name}"))
    admin.dispose()
    return server_url.set(database=name).render_as_string(hide_password=False)


@pytest.fixture
def empty_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    """A new database without tables. Alembic commands in the test use it too."""
    url = recreate_database("slotflow_test_empty")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = build_engine(make_settings(url))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_settings() -> Settings:
    """One migrated database for the whole run."""
    url = recreate_database("slotflow_test")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", url)
        command.upgrade(Config(str(ALEMBIC_INI)), "head")
    return make_settings(url)


@pytest.fixture
def settings(migrated_settings: Settings) -> Settings:
    """Settings for the migrated database, emptied before each test."""
    engine = build_engine(migrated_settings)
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users CASCADE"))
    engine.dispose()
    return migrated_settings


@pytest.fixture
def db(settings: Settings) -> Iterator[Session]:
    engine = build_engine(settings)
    with build_session_factory(engine)() as session:
        yield session
    engine.dispose()


@pytest.fixture
def redis_settings(settings: Settings) -> Iterator[Settings]:
    """Like `settings`, with a real and empty Redis. Other tests run without Redis."""
    server = os.environ["REDIS_URL"].rsplit("/", 1)[0]
    url = f"{server}/{TEST_REDIS_DATABASE}"
    with Redis.from_url(url) as redis:
        redis.flushdb()
        yield settings.model_copy(update={"redis_url": SecretStr(url)})
        redis.flushdb()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """A browser-like client that sends the CSRF header, as the frontend does."""
    with TestClient(create_app(settings), headers={CSRF_HEADER: "1"}) as client:
        yield client


LogIn = Callable[[str, Role], None]


@pytest.fixture
def log_in(client: TestClient, db: Session, settings: Settings) -> LogIn:
    """Switch the client to this person, and create their account on first use."""

    def switch(name: str, role: Role) -> None:
        email = f"{name}@example.com"
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash="unused", role=role)
            db.add(user)
            db.commit()
        client.cookies.clear()
        client.cookies.set(ACCESS_COOKIE, create_access_token(user.id, settings))

    return switch
