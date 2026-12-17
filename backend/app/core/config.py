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
    availability_cache_seconds: int = Field(default=20, ge=1, le=60)

    @field_validator("redis_url")
    @classmethod
    def require_redis(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must start with redis:// or rediss://")
        return value


class WorkerSettings(DatabaseSettings, RedisSettings):
    """What the worker and scheduler need. They never see the signing key either."""


class Settings(WorkerSettings):
    """API settings. Required values have no default, so the API refuses to start without them."""

    app_env: Literal["local", "test", "deployed"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=60, ge=5, le=240)

    @model_validator(mode="after")
    def reject_placeholder_secret_when_deployed(self) -> Self:
        if self.app_env == "deployed" and LOCAL_ONLY_MARKER in self.jwt_secret.get_secret_value():
            raise ValueError("JWT_SECRET is still the local placeholder")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.app_env == "deployed"


@lru_cache
def get_settings() -> Settings:
    return Settings()
