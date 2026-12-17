"""Role and ownership checks over HTTP.

Venues and bookings do not exist yet, so small test-only routes stand in for them.
"""

from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import ACCESS_COOKIE, CurrentActor, require_role
from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.domain import access
from app.domain.users import Actor, Role
from app.infrastructure.models import User
from app.main import create_app

pytestmark = pytest.mark.integration


def add_test_routes(app: FastAPI) -> None:
    @app.get("/api/test/owner-area")
    def owner_area(_: Annotated[Actor, Depends(require_role(Role.OWNER, Role.ADMIN))]) -> None:
        pass

    @app.get("/api/test/admin-area")
    def admin_area(_: Annotated[Actor, Depends(require_role(Role.ADMIN))]) -> None:
        pass

    @app.get("/api/test/venues-of/{owner_id}")
    def venue(owner_id: UUID, actor: CurrentActor) -> None:
        access.ensure_can_manage_venue(actor, venue_owner_id=owner_id)

    @app.get("/api/test/bookings-of/{customer_id}/at-venue-of/{owner_id}")
    def booking(customer_id: UUID, owner_id: UUID, actor: CurrentActor) -> None:
        access.ensure_can_view_booking(actor, customer_id=customer_id, venue_owner_id=owner_id)


@pytest.fixture
def users(db: Session) -> dict[str, UUID]:
    password_hash = hash_password("not used by these tests")
    roles = {
        "customer": Role.CUSTOMER,
        "other_customer": Role.CUSTOMER,
        "owner": Role.OWNER,
        "other_owner": Role.OWNER,
        "admin": Role.ADMIN,
    }
    people = {
        name: User(email=f"{name}@example.com", password_hash=password_hash, role=role)
        for name, role in roles.items()
    }
    db.add_all(people.values())
    db.commit()
    return {name: user.id for name, user in people.items()}


@pytest.fixture
def app_client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    add_test_routes(app)
    with TestClient(app) as client:
        yield client


def status_for(client: TestClient, settings: Settings, user_id: UUID, path: str) -> int:
    client.cookies.clear()
    client.cookies.set(ACCESS_COOKIE, create_access_token(user_id, settings))
    status: int = client.get(path).status_code
    return status


def test_protected_routes_require_login(app_client: TestClient) -> None:
    assert app_client.get("/api/test/owner-area").status_code == 401
    assert app_client.get("/api/test/admin-area").status_code == 401


def test_role_checks(app_client: TestClient, settings: Settings, users: dict[str, UUID]) -> None:
    expected = {
        "/api/test/owner-area": {"customer": 403, "owner": 200, "admin": 200},
        "/api/test/admin-area": {"customer": 403, "owner": 403, "admin": 200},
    }
    for path, outcomes in expected.items():
        for name, status in outcomes.items():
            assert status_for(app_client, settings, users[name], path) == status, (path, name)


def test_ownership_checks(
    app_client: TestClient, settings: Settings, users: dict[str, UUID]
) -> None:
    venue = f"/api/test/venues-of/{users['owner']}"
    booking = f"/api/test/bookings-of/{users['customer']}/at-venue-of/{users['owner']}"
    expected = {
        venue: {"owner": 200, "admin": 200, "other_owner": 403, "customer": 403},
        booking: {
            "customer": 200,
            "owner": 200,
            "admin": 200,
            "other_customer": 404,
            "other_owner": 404,
        },
    }
    for path, outcomes in expected.items():
        for name, status in outcomes.items():
            assert status_for(app_client, settings, users[name], path) == status, (path, name)
