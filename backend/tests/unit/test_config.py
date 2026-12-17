import pytest
from pydantic import ValidationError

from app.core.config import DatabaseSettings, Settings

VALID_URL = "postgresql+psycopg://u:s3cret@db/app"
VALID_KEY = "k" * 32


def test_api_refuses_to_start_without_required_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError) as error:
        Settings()
    assert {problem["loc"][0] for problem in error.value.errors()} == {
        "database_url",
        "jwt_secret",
    }


def test_migrations_do_not_need_the_signing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    DatabaseSettings()


@pytest.mark.parametrize("url", ["sqlite:///local.db", "postgresql://u:s3cret@db/app", "s3cret"])
def test_rejects_unsupported_database_urls_without_leaking_them(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ValidationError) as error:
        DatabaseSettings()
    assert "s3cret" not in str(error.value)


def test_rejects_a_short_signing_key_without_leaking_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.setenv("JWT_SECRET", "short-key")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "short-key" not in str(error.value)


def test_rejects_the_example_signing_key_when_deployed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.setenv("JWT_SECRET", "local-development-only-signing-key-change-me")
    monkeypatch.setenv("APP_ENV", "local")
    assert Settings().secure_cookies is False

    monkeypatch.setenv("APP_ENV", "deployed")
    with pytest.raises(ValidationError, match="local placeholder"):
        Settings()


def test_cookies_are_https_only_when_deployed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.setenv("JWT_SECRET", VALID_KEY)
    monkeypatch.setenv("APP_ENV", "deployed")
    assert Settings().secure_cookies is True


def test_secrets_are_hidden_when_settings_are_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.setenv("JWT_SECRET", VALID_KEY)
    printed = repr(Settings())
    assert "s3cret" not in printed
    assert VALID_KEY not in printed
