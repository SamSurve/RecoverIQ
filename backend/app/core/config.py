"""Application settings loaded from environment variables and project .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
ENV_FILE = PROJECT_ROOT / ".env"
DEFAULT_DB_PATH = (BACKEND_DIR / "recoveriq.db").resolve()
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"


class Settings(BaseSettings):
    """Runtime configuration for RecoverIQ auth, database, and compliance defaults."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "RecoverIQ"
    app_env: str = "development"
    database_url: str = DEFAULT_DATABASE_URL

    secret_key: str = Field(..., min_length=16)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1)
    idle_timeout_minutes: int = Field(default=15, ge=1)
    max_failed_logins: int = Field(default=5, ge=1)
    lockout_minutes: int = Field(default=15, ge=1)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @field_validator("database_url", mode="before")
    @classmethod
    def _default_blank_database_url(cls, value: str | None) -> str:
        if value is None:
            return DEFAULT_DATABASE_URL
        stripped = str(value).strip()
        return stripped or DEFAULT_DATABASE_URL

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS_ORIGINS into clean origin strings."""
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @field_validator("secret_key")
    @classmethod
    def _reject_blank_secret(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 16:
            raise ValueError("SECRET_KEY must be at least 16 non-whitespace characters.")
        return stripped

    @property
    def effective_token_ttl_minutes(self) -> int:
        """Enforce idle timeout by capping token lifetime at the shorter of expiry and idle."""
        return min(self.access_token_expire_minutes, self.idle_timeout_minutes)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings (requires SECRET_KEY in env or .env)."""
    return Settings()  # type: ignore[call-arg]
