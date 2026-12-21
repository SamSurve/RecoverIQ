"""Application settings loaded from environment variables and project .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
ENV_FILE = PROJECT_ROOT / ".env"
DEFAULT_DB_PATH = (BACKEND_DIR / "recoveriq.db").resolve()
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"

_KNOWN_WEAK_SECRETS: frozenset[str] = frozenset(
    {
        "secret",
        "password",
        "changeme",
        "dev-secret",
        "test-secret",
        "recoveriq-secret",
        "default-secret",
        "1234567890123456",
        "0123456789abcdef0123456789abcdef",
    }
)


def _is_weak_secret(value: str) -> bool:
    """Return True if a production secret looks trivially guessable or low-entropy."""
    cleaned = value.strip()
    if not cleaned:
        return True
    if cleaned.lower() in _KNOWN_WEAK_SECRETS:
        return True
    if len(set(cleaned)) < 6:
        return True
    return False


class Settings(BaseSettings):
    """Runtime configuration for RecoverIQ auth, database, and compliance defaults."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "RecoverIQ"
    environment: str = Field(
        default="development",
        validation_alias=AliasChoices("ENVIRONMENT", "APP_ENV"),
    )
    database_url: str = DEFAULT_DATABASE_URL
    db_pool_size: int = Field(default=10, ge=1, le=200)
    db_max_overflow: int = Field(default=20, ge=0, le=200)
    db_pool_timeout: int = Field(default=30, ge=1, le=300)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    redis_url: str = ""
    enable_in_app_scheduler: bool = True
    seed_demo_data: bool = False

    secret_key: str = Field(..., min_length=16)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1)
    sync_token_hours: int = Field(default=8, ge=1, le=24)
    idle_timeout_minutes: int = Field(default=15, ge=1)
    max_failed_logins: int = Field(default=5, ge=1)
    lockout_minutes: int = Field(default=15, ge=1)
    trust_proxy_headers: bool = False
    trusted_proxy_count: int = Field(default=1, ge=1, le=10)
    login_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    gateway_webhook_secret: str = ""
    field_encryption_key: str = ""
    blind_index_key: str = ""
    public_app_url: str = "http://localhost:5173"

    @property
    def app_env(self) -> str:
        """Backwards-compatible alias for the active runtime environment name."""
        return self.environment

    @property
    def is_production(self) -> bool:
        """Return True when running in production (disables demo overrides and mock gateway)."""
        return self.environment.strip().lower() in ("production", "prod")

    @field_validator("public_app_url", mode="before")
    @classmethod
    def _strip_public_app_url(cls, value: str | None) -> str:
        cleaned = str(value or "").strip().rstrip("/")
        return cleaned or "http://localhost:5173"

    @model_validator(mode="after")
    def _require_production_secrets(self) -> Settings:
        from app.core.encryption import is_placeholder_secret, parse_fernet_keys

        if is_placeholder_secret(self.secret_key):
            raise ValueError("SECRET_KEY must not use an example placeholder value.")
        if is_placeholder_secret(self.gateway_webhook_secret):
            raise ValueError("GATEWAY_WEBHOOK_SECRET must not use an example placeholder value.")
        if is_placeholder_secret(self.field_encryption_key):
            raise ValueError("FIELD_ENCRYPTION_KEY must not use an example placeholder value.")
        if is_placeholder_secret(self.blind_index_key):
            raise ValueError("BLIND_INDEX_KEY must not use an example placeholder value.")

        if self.field_encryption_key.strip():
            parse_fernet_keys(self.field_encryption_key)

        if self.is_production:
            if len(self.secret_key.strip()) < 32:
                raise ValueError(
                    "SECRET_KEY must be at least 32 characters in production."
                )
            if _is_weak_secret(self.secret_key):
                raise ValueError("SECRET_KEY is too weak for production.")
            if len(self.gateway_webhook_secret.strip()) < 16:
                raise ValueError(
                    "GATEWAY_WEBHOOK_SECRET must be set to at least 16 characters in production."
                )
            if _is_weak_secret(self.gateway_webhook_secret):
                raise ValueError("GATEWAY_WEBHOOK_SECRET is too weak for production.")
            if not self.field_encryption_key.strip():
                raise ValueError("FIELD_ENCRYPTION_KEY is required in production.")
            if len(self.blind_index_key.strip()) < 16:
                raise ValueError(
                    "BLIND_INDEX_KEY must be set to at least 16 characters in production."
                )
            if _is_weak_secret(self.blind_index_key):
                raise ValueError("BLIND_INDEX_KEY is too weak for production.")
            if self.secret_key.strip() == self.gateway_webhook_secret.strip():
                raise ValueError("GATEWAY_WEBHOOK_SECRET must differ from SECRET_KEY in production.")
            if self.secret_key.strip() == self.blind_index_key.strip():
                raise ValueError("BLIND_INDEX_KEY must differ from SECRET_KEY in production.")
        return self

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
