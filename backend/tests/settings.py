"""Settings for tests. None of these values is used anywhere else."""

from typing import Any

from pydantic import SecretStr

from app.core.config import Settings

UNREACHABLE_REDIS = "redis://127.0.0.1:1/0"
UNREACHABLE_DATABASE = "postgresql+psycopg://someone:s3cret@127.0.0.1:1/app"
TEST_JWT_SECRET = "test-only-signing-key-0123456789abcdef"


def make_settings(database_url: str = UNREACHABLE_DATABASE, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": "test",
        "database_url": SecretStr(database_url),
        "redis_url": SecretStr(UNREACHABLE_REDIS),
        "jwt_secret": SecretStr(TEST_JWT_SECRET),
        # Never use a developer's own keys from the environment.
        "razorpay_key_id": None,
        "razorpay_key_secret": None,
        "razorpay_webhook_secret": None,
        **overrides,
    }
    return Settings(**values)
