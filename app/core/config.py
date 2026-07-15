"""Application configuration loaded from environment variables."""
from enum import Enum
from functools import lru_cache
from typing import List

from pydantic import AliasChoices, Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"
    CI = "ci"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App ---
    APP_NAME: str = "POS + ERP API"
    APP_VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: Environment = Environment.DEVELOPMENT
    DEBUG: bool = False

    # --- Database ---
    RAW_DATABASE_URL: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "DATABASE_URL_OVERRIDE",
            "DATABASE_URL",
            "ERP_DATABASE_URL",
        ),
    )
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_INIT_RETRIES: int = Field(default=5, ge=1, le=30)
    DB_INIT_RETRY_SECONDS: float = Field(default=1.0, ge=0.1, le=30)
    DB_HEALTH_TIMEOUT_SECONDS: float = Field(default=5.0, ge=0.5, le=30)
    AUTO_CREATE_DATABASE: bool = False
    AUTO_CREATE_TABLES: bool = False

    # --- Security ---
    SECRET_KEY: str = Field(default="CHANGE_ME_IN_PRODUCTION_use_openssl_rand_hex_32")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = Field(default=6, ge=6, le=128)
    LOGIN_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=20)
    LOGIN_LOCK_SECONDS: int = Field(default=300, ge=30, le=86400)

    # --- CORS / middleware ---
    CORS_ORIGINS: str = "*"
    TRUSTED_HOSTS: str = "*"
    ENABLE_HTTPS_REDIRECT: bool = False
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = Field(default=120, ge=1, le=10000)
    RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    POS_GLOBAL_PRODUCT_CATALOG: bool = True

    # --- Logging ---
    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "logs/app.log"
    LOG_SQL: bool = False

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def trusted_hosts(self) -> List[str]:
        return [h.strip() for h in self.TRUSTED_HOSTS.split(",") if h.strip()]

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == Environment.PRODUCTION

    @computed_field
    @property
    def DATABASE_URL(self) -> str:
        """Async SQLAlchemy URL generated from the shared ERP database URL."""
        if not self.RAW_DATABASE_URL:
            raise ValueError("DATABASE_URL must be set to the shared ERP PostgreSQL database")
        return self._as_async_postgres_url(self.RAW_DATABASE_URL)

    @staticmethod
    def _as_async_postgres_url(value: str) -> str:
        normalized = value.strip()
        if normalized.startswith("postgresql://"):
            return normalized.replace("postgresql://", "postgresql+asyncpg://", 1)
        if normalized.startswith("postgres://"):
            return normalized.replace("postgres://", "postgresql+asyncpg://", 1)
        return normalized

    @field_validator("RAW_DATABASE_URL", mode="before")
    @classmethod
    def empty_database_url_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, value):
        if isinstance(value, str) and value.lower() in {"release", "prod", "production"}:
            return False
        return value

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}")
        return normalized

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.is_production:
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production")
            if self.SECRET_KEY.startswith("CHANGE_ME"):
                raise ValueError("SECRET_KEY must be set in production")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS cannot contain '*' in production")
            if "*" in self.trusted_hosts:
                raise ValueError("TRUSTED_HOSTS cannot contain '*' in production")
            if self.AUTO_CREATE_DATABASE or self.AUTO_CREATE_TABLES:
                raise ValueError("AUTO_CREATE_DATABASE/AUTO_CREATE_TABLES must be false in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
