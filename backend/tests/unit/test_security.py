from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretStr

from app.core import security
from tests.settings import TEST_JWT_SECRET, make_settings

PASSWORD = "correct horse battery"


def encode(secret: str = TEST_JWT_SECRET, **changes: Any) -> str:
    """Build a valid token, then change or remove (None) some of its claims."""
    now = datetime.now(UTC)
    claims = {
        "sub": str(uuid4()),
        "type": "access",
        "iss": "slotflow",
        "aud": "slotflow-api",
        "iat": now,
        "exp": now + timedelta(hours=1),
        **changes,
    }
    present = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(present, secret, algorithm="HS256")


def test_password_hash_is_salted_argon2id_and_verifies() -> None:
    first, second = security.hash_password(PASSWORD), security.hash_password(PASSWORD)
    assert first.startswith("$argon2id$")
    assert PASSWORD not in first
    assert first != second
    assert security.verify_password(PASSWORD, first)
    assert not security.verify_password("wrong password", first)


def test_password_check_fails_safely_without_a_usable_hash() -> None:
    assert not security.verify_password(PASSWORD, None)
    assert not security.verify_password(PASSWORD, "not-a-hash")


def test_token_round_trip_carries_only_the_minimum_claims() -> None:
    user_id = uuid4()
    token = security.create_access_token(user_id, make_settings())
    assert security.read_access_token(token, make_settings()) == user_id
    claims = jwt.decode(token, options={"verify_signature": False})
    assert set(claims) == {"sub", "type", "iss", "aud", "iat", "exp"}


def test_the_helper_builds_tokens_that_are_valid_until_changed() -> None:
    security.read_access_token(encode(), make_settings())


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("", id="empty"),
        pytest.param("not.a.token", id="garbage"),
        pytest.param(encode(secret="another-signing-key-0123456789abcdef"), id="wrong key"),
        pytest.param(encode(exp=datetime.now(UTC) - timedelta(seconds=1)), id="expired"),
        pytest.param(encode(exp=None), id="never expires"),
        pytest.param(encode(type="refresh"), id="wrong type"),
        pytest.param(encode(type=None), id="no type"),
        pytest.param(encode(iss="someone-else"), id="wrong issuer"),
        pytest.param(encode(aud="another-api"), id="wrong audience"),
        pytest.param(encode(sub="not-a-uuid"), id="bad subject"),
    ],
)
def test_rejects_invalid_tokens(token: str) -> None:
    with pytest.raises(security.InvalidTokenError):
        security.read_access_token(token, make_settings())


def test_the_previous_key_keeps_working_while_keys_are_changed() -> None:
    old = "previous-signing-key-0123456789abcdef"
    user_id = uuid4()
    token = security.create_access_token(user_id, make_settings(jwt_secret=SecretStr(old)))
    changing = make_settings(jwt_previous_secret=SecretStr(old))
    assert security.read_access_token(token, changing) == user_id
    with pytest.raises(security.InvalidTokenError):
        security.read_access_token(token, make_settings())
    # New tokens always use the new key.
    new = security.create_access_token(user_id, changing)
    assert security.read_access_token(new, make_settings()) == user_id


def test_rejects_an_unsigned_token() -> None:
    claims = jwt.decode(encode(), options={"verify_signature": False})
    unsigned = jwt.encode(claims, None, algorithm="none")
    with pytest.raises(security.InvalidTokenError):
        security.read_access_token(unsigned, make_settings())
