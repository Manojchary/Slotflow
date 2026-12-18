"""Application settings, loaded from environment variables and checked at startup."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

# Marks the placeholder in .env.example, which must never sign tokens on a real server.
LOCAL_ONLY_MARKER = "local-development-only"


class DatabaseSettings(BaseSettings):
    """What migrations and maintenance commands need. They never see the signing key."""

    # Validation errors must never echo a secret back into the logs.
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=5, ge=0)
    db_connect_timeout_seconds: int = Field(default=3, ge=1)
    # PostgreSQL gives up after this long, so that one stuck query cannot block everyone.
    db_lock_timeout_ms: int = Field(default=5_000, ge=1)
    db_statement_timeout_ms: int = Field(default=15_000, ge=1)

    @field_validator("database_url")
    @classmethod
    def require_postgresql(cls, value: SecretStr) -> SecretStr:
        try:
            driver = make_url(value.get_secret_value()).drivername
        except ArgumentError:
            raise ValueError("DATABASE_URL is not a valid database URL") from None
        if driver != "postgresql+psycopg":
            raise ValueError("DATABASE_URL must start with postgresql+psycopg://")
        return value


class RedisSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    redis_url: SecretStr
    # Redis is optional, so give up on it quickly.
    redis_timeout_seconds: float = Field(default=0.5, gt=0, le=5)
    # Zero turns the cache off.
    availability_cache_seconds: int = Field(default=20, ge=0, le=60)

    @field_validator("redis_url")
    @classmethod
    def require_redis(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must start with redis:// or rediss://")
        return value


class WorkerSettings(DatabaseSettings, RedisSettings):
    """What the worker and scheduler need. They never see the signing key either."""

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class Settings(WorkerSettings):
    """API settings. Required values have no default, so the API refuses to start without them."""

    app_env: Literal["local", "test", "deployed"] = "local"

    jwt_secret: SecretStr = Field(min_length=32)
    # Set this to the old key while changing `jwt_secret`, so that nobody is logged out.
    jwt_previous_secret: SecretStr | None = Field(default=None, min_length=32)
    # A header with the customer's address, for the login limits. Set it only when nobody can reach
    # the API except through the proxy that writes this header.
    client_address_header: str | None = None
    access_token_minutes: int = Field(default=60, ge=5, le=240)

    # Payments stay off until these are set. An empty value counts as not set.
    razorpay_key_id: str | None = None
    razorpay_key_secret: SecretStr | None = None
    razorpay_webhook_secret: SecretStr | None = None

    @field_validator(
        "jwt_previous_secret",
        "razorpay_key_id",
        "razorpay_key_secret",
        "razorpay_webhook_secret",
        mode="before",
    )
    @classmethod
    def treat_empty_as_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("razorpay_key_id")
    @classmethod
    def allow_only_test_mode(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("rzp_test_"):
            raise ValueError("RAZORPAY_KEY_ID must be a test mode key, starting with rzp_test_")
        return value

    @model_validator(mode="after")
    def check_razorpay_secrets(self) -> Self:
        if (self.razorpay_key_id is None) != (self.razorpay_key_secret is None):
            raise ValueError("Set both RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET, or neither")
        if self.razorpay_key_secret and self.razorpay_key_secret == self.razorpay_webhook_secret:
            raise ValueError("RAZORPAY_WEBHOOK_SECRET must differ from RAZORPAY_KEY_SECRET")
        return self

    @model_validator(mode="after")
    def reject_placeholder_secret_when_deployed(self) -> Self:
        for key in (self.jwt_secret, self.jwt_previous_secret):
            if self.app_env == "deployed" and key and LOCAL_ONLY_MARKER in key.get_secret_value():
                raise ValueError("JWT_SECRET is still the local placeholder")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.app_env == "deployed"


@lru_cache
def get_settings() -> Settings:
    return Settings()
