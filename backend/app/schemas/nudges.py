"""Pydantic schemas for Module 6 digital nudges and contact-attempt history."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import ContactChannel, ContactStatus


class NudgeSendRequest(BaseModel):
    """Optional channel selection and non-production timestamp override for nudges."""

    channel: ContactChannel | None = Field(
        default=None,
        description="Digital channel (WHATSAPP, SMS, or EMAIL). Defaults to configured order.",
    )
    at: datetime | None = Field(
        default=None,
        description=(
            "Optional timestamp override for demo/testing ONLY when ENVIRONMENT is not production "
            "(e.g. '2026-12-19T21:00:00+05:30'). Naive values are interpreted in the configured timezone."
        ),
    )


class PaymentLinkSummary(BaseModel):
    """Payment link metadata returned to the authorized manager who triggered a nudge."""

    id: int
    token: str
    url: str
    expires_at: datetime


class NudgeResultResponse(BaseModel):
    """Outcome of a single nudge decision (SENT, BLOCKED_*, or SKIPPED)."""

    case_id: int
    attempt_id: int | None = None
    channel: ContactChannel | None = None
    status: str
    reason: str
    language: str | None = None
    sent_at: datetime
    is_mock: bool = True
    amount_due: Decimal | None = None
    payment_link: PaymentLinkSummary | None = None


class NudgeRunResponse(BaseModel):
    """Summary returned by POST /nudges/run."""

    evaluated: int
    sent: int
    blocked_quiet_hours: int
    blocked_frequency_cap: int
    skipped: int
    results: list[NudgeResultResponse]


class ContactAttemptItem(BaseModel):
    """Row returned by GET /cases/{id}/contact-attempts."""

    id: int
    case_id: int
    channel: ContactChannel
    status: ContactStatus
    reason: str
    message: str | None = None
    language: str | None = None
    sent_at: datetime
    is_mock: bool


class ContactAttemptListResponse(BaseModel):
    """List wrapper for GET /cases/{id}/contact-attempts."""

    case_id: int
    items: list[ContactAttemptItem]
