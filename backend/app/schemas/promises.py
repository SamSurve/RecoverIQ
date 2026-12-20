"""Pydantic schemas for Module 7 promise-to-pay tracking and broken-promise escalations."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import CaseStatus, EscalationAction, PromiseStatus
from app.utils.offline import normalize_client_action_id


def _strip_required(value: str, label: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label} cannot be blank.")
    return stripped


class PromiseCreateRequest(BaseModel):
    """Body for POST /cases/{id}/promises (AGENT only, own cases)."""

    promised_date: date
    promised_amount: Decimal = Field(..., gt=Decimal("0"))
    note: str | None = Field(default=None, max_length=1000)
    client_action_id: str | None = Field(default=None, max_length=64)
    captured_at: datetime | None = None

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("client_action_id")
    @classmethod
    def _validate_client_action_id(cls, value: str | None) -> str | None:
        return normalize_client_action_id(value)


class PromiseCancelRequest(BaseModel):
    """Body for POST /promises/{id}/cancel."""

    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return _strip_required(value, "Reason")


class PromiseCheckRequest(BaseModel):
    """Optional non-production evaluation timestamp for POST /promises/check."""

    at: datetime | None = Field(
        default=None,
        description=(
            "Optional timestamp override for demo/testing ONLY when ENVIRONMENT is not production. "
            "Naive values are interpreted in the configured timezone."
        ),
    )


class PromiseItem(BaseModel):
    """Serialized promise-to-pay record returned by promise endpoints."""

    id: int
    case_id: int
    promised_date: date
    promised_amount: Decimal
    note: str | None = None
    status: PromiseStatus
    cancel_reason: str | None = None
    escalated_to: int | None = None
    escalated_to_username: str | None = None
    created_by: int
    created_by_username: str | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None
    case_status: CaseStatus | None = None
    next_action: str | None = None
    risk_score: int | None = None
    borrower_name: str | None = None
    phone: str | None = None
    client_action_id: str | None = None
    captured_at: datetime | None = None
    recorded_offline: bool = False
    duplicate: bool = False


class PromiseListResponse(BaseModel):
    """Paginated response wrapper for GET /promises."""

    items: list[PromiseItem]
    total: int
    page: int
    page_size: int


class CasePromisesResponse(BaseModel):
    """List wrapper for GET /cases/{id}/promises."""

    case_id: int
    items: list[PromiseItem]


class EscalationCheckItem(BaseModel):
    """Summary of one broken-promise escalation triggered by check_promises."""

    case_id: int
    promise_id: int
    escalated_to: int | None = None
    escalated_to_username: str | None = None
    score_before: int | None = None
    score_after: int
    broken_promises: int
    case_status: CaseStatus
    next_action: str


class PromiseCheckResponse(BaseModel):
    """Summary returned by POST /promises/check."""

    evaluated_at: datetime
    checked: int
    kept: int
    broken: int
    still_open: int
    escalations: list[EscalationCheckItem]


class EscalationItem(BaseModel):
    """Broken-promise escalated case returned by GET /escalations."""

    case_id: int
    case_reference: str | None = None
    masked_account: str | None = None
    promise_id: int
    borrower_name: str
    phone: str
    assigned_agent_id: int | None = None
    assigned_agent_username: str | None = None
    escalated_to: int | None = None
    escalated_to_username: str | None = None
    promised_date: date
    promised_amount: Decimal
    broken_promises: int
    risk_score: int | None = None
    score_before: int | None = None
    score_after: int | None = None
    score_band: str | None = None
    case_status: CaseStatus
    reason: str
    next_action: str
    next_action_note: str | None = None
    escalated_at: datetime | None = None
    acknowledged_by: str | None = None
    acknowledged_by_name: str | None = None
    acknowledged_at: datetime | None = None


class EscalationListResponse(BaseModel):
    """Paginated response wrapper for GET /escalations."""

    items: list[EscalationItem]
    total: int
    page: int
    page_size: int


class EscalationAcknowledgeRequest(BaseModel):
    """Body for POST /escalations/{case_id}/acknowledge."""

    next_action: EscalationAction
    note: str = Field(..., min_length=1, max_length=1000)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str) -> str:
        return _strip_required(value, "Note")


class EscalationAcknowledgeResponse(BaseModel):
    """Confirmation returned by POST /escalations/{case_id}/acknowledge."""

    case_id: int
    promise_id: int
    next_action: str
    note: str
    case_status: CaseStatus
    acknowledged_by: str
    acknowledged_at: datetime
