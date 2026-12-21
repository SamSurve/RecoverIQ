"""Pydantic schemas for RecoverIQ authentication endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import UserRole


class LoginRequest(BaseModel):
    """Credentials payload for POST /auth/login."""

    username: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=1, max_length=256)


class UserSummary(BaseModel):
    """Safe user profile returned by auth endpoints (never includes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: UserRole
    pin_codes: list[str]
    branch: str | None = None
    region: str | None = None
    last_login_at: datetime | None = None


class TokenResponse(BaseModel):
    """Bearer JWT response returned by login and refresh endpoints."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    sync_token: str | None = None
    sync_expires_in: int | None = None
    user: UserSummary


class LogoutRequest(BaseModel):
    """Optional logout payload carrying an agent's sync token to revoke alongside logout."""

    model_config = ConfigDict(extra="forbid")

    sync_token: str | None = Field(default=None, max_length=2048)


class MessageResponse(BaseModel):
    """Generic status message response."""

    message: str


class TestAccessResponse(BaseModel):
    """Payload returned by RBAC smoke-test routes."""

    scope: str
    user_id: int
    role: UserRole
    visible_user_count: int
