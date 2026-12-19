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
    last_login_at: datetime | None = None


class TokenResponse(BaseModel):
    """Bearer JWT response returned by login and refresh endpoints."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserSummary


class MessageResponse(BaseModel):
    """Generic status message response."""

    message: str


class TestAccessResponse(BaseModel):
    """Payload returned by RBAC smoke-test routes."""

    scope: str
    user_id: int
    role: UserRole
    visible_user_count: int
