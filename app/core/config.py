"""Application configuration loaded from environment variables."""
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import List
from urllib.parse import quote_plus

from pydantic import Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Environment(str, Enum):
    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"
    DOCKER = "docker"
    CI = "ci"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            PROJECT_ROOT / ".env",
            PROJECT_ROOT / ".env.local",
            PROJECT_ROOT / ".env.development",
            PROJECT_ROOT / ".env.production",
            PROJECT_ROOT / ".env.test",
        ),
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
    DATABASE_URL_OVERRIDE: str | None = None
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = Field(default=5432, ge=1, le=65535)
    POSTGRES_DB: str = Field(default="pos_erp", min_length=1)
    POSTGRES_USER: str = Field(default="pos", min_length=1)
    POSTGRES_PASSWORD: str = Field(default="pos", min_length=1)
    POSTGRES_DRIVER: str = "postgresql+asyncpg"
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_INIT_RETRIES: int = Field(default=5, ge=1, le=30)
    DB_INIT_RETRY_SECONDS: float = Field(default=1.0, ge=0.1, le=30)
    AUTO_CREATE_DATABASE: bool = True
    AUTO_CREATE_TABLES: bool = True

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
        """Async SQLAlchemy URL generated from validated DB settings."""
        if self.DATABASE_URL_OVERRIDE:
            return self.DATABASE_URL_OVERRIDE
        user = quote_plus(self.POSTGRES_USER)
        password = quote_plus(self.POSTGRES_PASSWORD)
        host = self.POSTGRES_HOST
        database = quote_plus(self.POSTGRES_DB)
        return (
            f"{self.POSTGRES_DRIVER}://{user}:{password}"
            f"@{host}:{self.POSTGRES_PORT}/{database}"
        )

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

    @field_validator("POSTGRES_DRIVER")
    @classmethod
    def validate_postgres_driver(cls, value: str) -> str:
        if value != "postgresql+asyncpg" and not value.startswith("sqlite"):
            raise ValueError("POSTGRES_DRIVER must be postgresql+asyncpg or sqlite")
        return value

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
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
