import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_startup_settings_require_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="database_url"):
        Settings()


@pytest.mark.parametrize("url", ["sqlite:///local.db", "postgresql://u:s3cret@db/app", "s3cret"])
def test_rejects_unsupported_database_urls_without_leaking_them(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "s3cret" not in str(error.value)


def test_database_url_is_hidden_when_settings_are_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:s3cret@db/app")
    assert "s3cret" not in repr(Settings())
