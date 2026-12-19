"""Pydantic schemas for Module 7 borrower disputes."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import (
    CaseStatus,
    DisputeOutcome,
    DisputeReasonCode,
    DisputeStatus,
)


class DisputeCreateRequest(BaseModel):
    """Body for POST /cases/{id}/disputes (AGENT only, own cases)."""

    reason_code: DisputeReasonCode
    description: str = Field(..., min_length=1, max_length=2000)

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Description cannot be blank.")
        return stripped


class DisputeResolveRequest(BaseModel):
    """Body for POST /disputes/{id}/resolve (owner or higher manager only)."""

    outcome: DisputeOutcome
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class DisputeItem(BaseModel):
    """Serialized dispute record returned by dispute endpoints."""

    id: int
    case_id: int
    case_reference: str | None = None
    masked_account: str | None = None
    reason_code: str | None = None
    description: str
    status: DisputeStatus
    owner_id: int | None = None
    owner_username: str | None = None
    created_by: int | None = None
    created_by_username: str | None = None
    resolution_outcome: str | None = None
    resolution_note: str | None = None
    resolved_by: int | None = None
    resolved_by_username: str | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None
    case_status: CaseStatus | None = None
    borrower_name: str | None = None
    account_number: str | None = None
    phone: str | None = None


class DisputeListResponse(BaseModel):
    """Paginated response wrapper for GET /disputes."""

    items: list[DisputeItem]
    total: int
    page: int
    page_size: int


class CaseDisputesResponse(BaseModel):
    """List wrapper for GET /cases/{id}/disputes."""

    case_id: int
    items: list[DisputeItem]
