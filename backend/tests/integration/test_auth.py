from typing import Any

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import cli
from app.api.deps import ACCESS_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.domain.users import Role
from app.infrastructure.models import User
from app.main import create_app
from app.services import auth_service

pytestmark = pytest.mark.integration

EMAIL = "asha@example.com"
PASSWORD = "correct horse battery"


def register(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/register", json={"email": email, "password": password})


def login(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


# Registration


def test_register_creates_a_customer_with_a_hashed_password(
    client: TestClient, db: Session
) -> None:
    response = register(client, email="Asha@Example.COM")
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "email", "role"}
    assert (body["email"], body["role"]) == (EMAIL, "customer")
    assert ACCESS_COOKIE not in response.cookies

    user = db.scalars(select(User)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    assert user.created_at.utcoffset() is not None


def test_register_rejects_the_same_email_in_another_case(client: TestClient) -> None:
    assert register(client).status_code == 201
    response = register(client, email=EMAIL.upper())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize(
    ("payload", "status", "code"),
    [
        ({"email": EMAIL}, 400, "malformed_request"),
        ({"email": EMAIL, "password": 12345678901234}, 400, "malformed_request"),
        ({"email": EMAIL, "password": PASSWORD, "role": "admin"}, 400, "malformed_request"),
        ({"email": "not-an-email", "password": PASSWORD}, 422, "invalid_input"),
        ({"email": EMAIL, "password": "tooshort123"}, 422, "invalid_input"),
        ({"email": EMAIL, "password": "x" * 129}, 422, "invalid_input"),
    ],
)
def test_register_rejects_invalid_input_without_echoing_it(
    client: TestClient, db: Session, payload: dict[str, Any], status: int, code: str
) -> None:
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    if "password" in payload:
        assert str(payload["password"]) not in response.text
    assert db.scalars(select(User)).all() == []


def test_password_length_problem_is_explained(client: TestClient) -> None:
    problem = register(client, password="tooshort123").json()["error"]["fields"]
    assert problem == [{"field": "password", "message": "Use between 12 and 128 characters."}]


def test_unreadable_json_is_a_malformed_request(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register", content="{", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400


def test_database_rejects_an_email_that_is_not_normalized(db: Session) -> None:
    with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
        db.execute(text("INSERT INTO users (email, password_hash) VALUES ('A@example.com', 'x')"))


# Login, logout and the session cookie


def test_login_sets_a_protected_cookie_and_identifies_the_user(client: TestClient) -> None:
    register(client)
    response = login(client, email="ASHA@example.com")
    assert response.status_code == 200

    cookie = response.headers["set-cookie"].lower()
    for attribute in ("httponly", "samesite=lax", "path=/api", "max-age=3600"):
        assert attribute in cookie
    assert client.cookies[ACCESS_COOKIE] not in response.text

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == EMAIL


def test_login_gives_one_answer_for_every_kind_of_failure(client: TestClient, db: Session) -> None:
    register(client)
    register(client, email="disabled@example.com")
    db.execute(text("UPDATE users SET is_active = false WHERE email = 'disabled@example.com'"))
    db.commit()

    failures = [
        login(client, password="wrong password"),
        login(client, email="nobody@example.com"),
        login(client, email="disabled@example.com"),
    ]
    assert [response.status_code for response in failures] == [401, 401, 401]
    assert len({response.text for response in failures}) == 1
    assert ACCESS_COOKIE not in client.cookies


def test_logout_removes_the_cookie(client: TestClient) -> None:
    register(client)
    login(client)
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert ACCESS_COOKIE not in client.cookies
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_requires_a_valid_login(client: TestClient) -> None:
    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "not_authenticated"

    client.cookies.set(ACCESS_COOKIE, "forged.token.value", path="/api")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_disabling_or_deleting_a_user_ends_an_existing_login(
    client: TestClient, db: Session
) -> None:
    register(client)
    login(client)
    db.execute(text("UPDATE users SET is_active = false"))
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401

    db.execute(text("DELETE FROM users"))
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_changes_without_the_csrf_header_are_blocked(settings: Settings) -> None:
    with TestClient(create_app(settings)) as bare_client:
        response = login(bare_client)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "csrf_header_missing"
        allowed = bare_client.post("/api/v1/auth/logout", headers={CSRF_HEADER: "1"})
        assert allowed.status_code == 204


def test_unknown_addresses_use_the_standard_error_shape(client: TestClient) -> None:
    response = client.get("/api/v1/nothing-here")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_outdated_password_hash_is_upgraded_at_login(db: Session) -> None:
    old_hash = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(PASSWORD)
    db.add(User(email=EMAIL, password_hash=old_hash))
    db.commit()

    user = auth_service.authenticate(db, email=EMAIL, password=PASSWORD)
    assert user.password_hash != old_hash
    auth_service.authenticate(db, email=EMAIL, password=PASSWORD)


# Roles


def test_set_role_command_changes_a_registered_user(
    client: TestClient,
    db: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    register(client)
    login(client)
    monkeypatch.setenv("DATABASE_URL", settings.database_url.get_secret_value())

    assert cli.main(["set-role", "Asha@example.com", "admin"]) == 0
    assert db.scalars(select(User)).one().role is Role.ADMIN
    # The role comes from the database, so an existing login sees the change at once.
    assert client.get("/api/v1/auth/me").json()["role"] == "admin"

    assert cli.main(["set-role", "nobody@example.com", "owner"]) == 1
    assert "No account" in capsys.readouterr().err
