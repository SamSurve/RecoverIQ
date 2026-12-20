"""Pydantic schemas for Module 6 payment links, payments, mock gateway, webhooks, and receipts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import CaseStatus, PaymentMode, PaymentStatus


class PublicPaymentLinkResponse(BaseModel):
    """Public borrower payment-link response (first name only, zero sensitive PII)."""

    first_name: str
    amount_due: Decimal
    original_amount: Decimal
    amount_paid: Decimal
    status: str
    payment_summary: str
    expires_at: datetime
    do_not_contact: bool = False
    preferred_language: str = "en"
    is_mock: bool = True
    demo_label: str = "Demo payment, no real money"


class PublicOptOutResponse(BaseModel):
    """Confirmation returned after a borrower opts out of reminder messages via link."""

    opted_out: bool
    message: str


class PaymentInitiateRequest(BaseModel):
    """Optional amount for POST /pay/{token}/initiate (defaults to remaining amount due)."""

    amount: Decimal | None = Field(
        default=None,
        gt=0,
        description="Payment amount (> 0 and <= remaining amount due). Defaults to full amount due.",
    )


class OnSpotPaymentRequest(BaseModel):
    """Required positive amount for agent on-spot payment initiation."""

    amount: Decimal = Field(
        ...,
        gt=0,
        description="Collected amount (> 0 and <= remaining amount due).",
    )


class PaymentInitiateResponse(BaseModel):
    """Response returned when initiating a LINK or ON_SPOT payment (always INITIATED)."""

    payment_id: int
    case_id: int | None = None
    amount: Decimal
    mode: PaymentMode
    status: PaymentStatus
    idempotency_key: str
    gateway_reference: str
    is_mock: bool = True
    checkout_label: str = "MOCK gateway checkout (no real money)"


class PaymentDetailResponse(BaseModel):
    """Authenticated payment status snapshot (used for polling confirmation)."""

    id: int
    case_id: int
    amount: Decimal
    mode: PaymentMode
    status: PaymentStatus
    gateway_reference: str | None = None
    confirmed_at: datetime | None = None
    case_status: CaseStatus
    amount_paid: Decimal
    amount_due: Decimal
    payment_summary: str
    receipt_available: bool
    is_mock: bool = True


class PublicPaymentStatusResponse(BaseModel):
    """Minimal public payment status snapshot for /pay/{token} polling (no PII)."""

    id: int
    amount: Decimal
    status: PaymentStatus
    gateway_reference: str | None = None
    confirmed_at: datetime | None = None
    case_status: CaseStatus
    amount_due: Decimal
    payment_summary: str
    receipt_available: bool
    is_mock: bool = True


class CasePaymentsResponse(BaseModel):
    """Payment history summary for a single case."""

    case_id: int
    amount_paid: Decimal
    amount_due: Decimal
    payment_summary: str
    items: list[PaymentDetailResponse]


class ReceiptResponse(BaseModel):
    """MOCK payment receipt with masked account number and zero personal contact data."""

    receipt_number: str
    payment_id: int
    gateway_reference: str | None = None
    masked_account: str
    amount: Decimal
    amount_due_after: Decimal
    case_status: CaseStatus
    payment_summary: str
    mode: PaymentMode
    confirmed_at: datetime
    is_mock: bool = True
    label: str = "MOCK RECEIPT - Demo payment, no real money"


class MockGatewayPayRequest(BaseModel):
    """Non-production mock gateway trigger that sends a signed webhook to /webhooks/gateway."""

    gateway_reference: str = Field(..., min_length=1, max_length=128)
    outcome: Literal["SUCCESS", "FAILED"]
    amount: Decimal | None = Field(
        default=None,
        gt=0,
        description="Optional override to test webhook amount-mismatch rejection.",
    )


class MockGatewayPayResponse(BaseModel):
    """Result forwarded from the real signed webhook endpoint."""

    gateway_reference: str
    webhook_status_code: int
    webhook_response: dict
    is_mock: bool = True
