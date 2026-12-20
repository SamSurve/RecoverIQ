"""Pydantic schemas for Module 10 borrower notes and manager sentiment overrides."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    ALLOWED_NOTE_LANGUAGES,
    NoteReasonCode,
    NoteSentiment,
    NoteSource,
)
from app.utils.offline import normalize_client_action_id


class BorrowerNoteCreateRequest(BaseModel):
    """Payload for POST /cases/{case_id}/notes (keeps borrower's words verbatim)."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=2000)
    language: str = Field(default="en", min_length=2, max_length=16)
    source: NoteSource = NoteSource.TYPED
    reason_code: NoteReasonCode | None = None
    stated_promise_date: date | None = None
    client_action_id: str | None = Field(default=None, max_length=64)
    captured_at: datetime | None = None

    @field_validator("client_action_id")
    @classmethod
    def _validate_client_action_id(cls, value: str | None) -> str | None:
        return normalize_client_action_id(value)

    @field_validator("text")
    @classmethod
    def _validate_non_blank_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Note text cannot be blank.")
        if len(value) > 2000:
            raise ValueError("Note text must be 2000 characters or fewer.")
        # Keep the borrower's confirmed words exactly as provided.
        return value

    @field_validator("language")
    @classmethod
    def _validate_language(cls, value: str) -> str:
        code = (value or "").strip().lower()
        if code not in ALLOWED_NOTE_LANGUAGES:
            allowed = ", ".join(ALLOWED_NOTE_LANGUAGES)
            raise ValueError(f"Unsupported language '{value}'. Allowed codes: {allowed}.")
        return code


class SentimentOverrideRequest(BaseModel):
    """Manager correction for a borrower note's rule-based sentiment label."""

    model_config = ConfigDict(extra="forbid")

    sentiment: NoteSentiment
    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if len(cleaned) < 3:
            raise ValueError("Override reason must be at least 3 characters.")
        return cleaned


class BorrowerNoteItem(BaseModel):
    """Serialized borrower note returned to the assigned agent or managers in scope."""

    id: int
    case_id: int
    agent_id: int
    agent_name: str
    text: str
    language: str
    source: NoteSource
    reason_code: str | None = None
    stated_promise_date: date | None = None
    sentiment: NoteSentiment | None = None
    sentiment_score: float | None = None
    sentiment_matches: list[dict[str, Any]] = Field(default_factory=list)
    sentiment_original: str | None = None
    sentiment_original_score: float | None = None
    sentiment_override_reason: str | None = None
    sentiment_overridden_by: int | None = None
    sentiment_overridden_at: datetime | None = None
    created_at: datetime
    client_action_id: str | None = None
    captured_at: datetime | None = None
    recorded_offline: bool = False
    duplicate: bool = False


class BorrowerNoteListResponse(BaseModel):
    """Response wrapper for GET /cases/{case_id}/notes."""

    case_id: int
    latest_sentiment: NoteSentiment | None = None
    latest_sentiment_score: float | None = None
    items: list[BorrowerNoteItem]
