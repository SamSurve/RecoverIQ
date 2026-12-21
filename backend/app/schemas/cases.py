"""Pydantic schemas for Module 3 CSV intake, ranked case queue, and case detail."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.models.enums import CaseChannel, CaseStatus
from app.schemas.allocation import AllocationRunResponse


class SkippedRow(BaseModel):
    """Validation failure details for a single skipped CSV row."""

    row: int
    masked_account: str | None = None
    reason: str


class IntakeSummaryResponse(BaseModel):
    """Summary returned by POST /cases/intake."""

    created: int
    updated: int
    skipped: list[SkippedRow]
    duplicates_blocked: int
    allocation: AllocationRunResponse | None = None


class BorrowerMasked(BaseModel):
    """Borrower summary with phone masked for API responses."""

    id: int
    full_name: str
    phone: str
    email: str | None = None
    address: str | None = None
    city: str
    state: str
    pin_code: str
    preferred_language: str
    do_not_contact: bool = False
    do_not_contact_at: datetime | None = None
    do_not_contact_source: str | None = None


class LoanAccountSummary(BaseModel):
    """Loan account metrics attached to a collection case."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    masked_account: str
    loan_amount: Decimal
    emi_amount: Decimal
    overdue_amount: Decimal
    missed_emis: int
    dpd: int
    broken_promises: int = 0
    last_payment_date: date | None = None


class RiskScoreHistoryItem(BaseModel):
    """Single immutable risk_scores history entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    score: int
    band: str
    reasons: list[str]
    model_version: str
    created_at: datetime


class ScoreOverrideItem(BaseModel):
    """Temporary manager score override attached to a case (never replaces computed history)."""

    id: int
    case_id: int
    original_score: int
    override_score: int
    original_band: str
    override_band: str
    delta: int
    reason: str
    created_by: int
    created_by_name: str | None = None
    created_by_role: str | None = None
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    active: bool


class ScoreOverrideRequest(BaseModel):
    """Validated payload for POST /cases/{id}/score-override."""

    model_config = ConfigDict(extra="forbid")

    new_band: Literal["HIGH", "MEDIUM", "LOW"] | None = None
    new_score: StrictInt | None = Field(default=None, ge=0, le=100)
    reason: str = Field(..., min_length=10, max_length=500)
    expires_in_days: StrictInt = Field(default=7, ge=1, le=30)


class CaseListItem(BaseModel):
    """Row returned in GET /cases ranked queue."""

    id: int
    case_reference: str
    masked_account: str
    status: CaseStatus
    channel: CaseChannel | None = None
    risk_score: int | None = None
    original_risk_score: int | None = None
    score_band: str | None = None
    active_override: ScoreOverrideItem | None = None
    is_default: bool
    assigned_agent_id: int | None = None
    assigned_agent_name: str | None = None
    assigned_agent_username: str | None = None
    branch: str | None = None
    region: str | None = None
    portfolio_code: str | None = None
    next_action: str | None = None
    last_activity_at: datetime
    borrower_name: str
    phone: str
    city: str
    pin_code: str
    overdue_amount: Decimal
    dpd: int
    missed_emis: int
    created_at: datetime
    updated_at: datetime


class CaseListResponse(BaseModel):
    """Paginated response wrapper for GET /cases."""

    items: list[CaseListItem]
    total: int
    page: int
    page_size: int


class CaseDetailResponse(BaseModel):
    """Detailed case view returned by GET /cases/{id}."""

    id: int
    status: CaseStatus
    channel: CaseChannel | None = None
    risk_score: int | None = None
    original_risk_score: int | None = None
    score_band: str | None = None
    active_override: ScoreOverrideItem | None = None
    reasons: list[str]
    is_default: bool
    assigned_agent_id: int | None = None
    branch: str | None = None
    region: str | None = None
    portfolio_code: str | None = None
    next_action: str | None = None
    next_action_note: str | None = None
    borrower: BorrowerMasked
    account: LoanAccountSummary
    amount_paid: Decimal = Decimal("0.00")
    amount_due: Decimal = Decimal("0.00")
    payment_summary: str = "UNPAID"
    contact_reveal_count: int = 0
    score_history: list[RiskScoreHistoryItem]
    created_at: datetime
    updated_at: datetime


class RevealContactRequest(BaseModel):
    """Reason code required to temporarily reveal a borrower's full phone number."""

    reason: Literal["CALL_BORROWER", "VERIFY_IDENTITY"]


class RevealContactResponse(BaseModel):
    """One-time unmasked phone reveal payload (Cache-Control: no-store)."""

    case_id: int
    phone: str
    reason: Literal["CALL_BORROWER", "VERIFY_IDENTITY"]
    expires_in_seconds: int = 30


class ContactPreferenceRequest(BaseModel):
    """Manager update for borrower digital-reminder opt-out preference."""

    do_not_contact: bool
    reason: str = Field(..., min_length=3, max_length=255)


class ContactPreferenceResponse(BaseModel):
    """Updated borrower opt-out status returned by POST /cases/{id}/contact-preference."""

    case_id: int
    borrower_id: int
    do_not_contact: bool
    do_not_contact_at: datetime | None = None
    do_not_contact_source: str | None = None
