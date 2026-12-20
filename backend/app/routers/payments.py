"""Module 6 routes for public payment links, on-spot payments, mock gateway, webhooks, and receipts."""

from __future__ import annotations

import json
from datetime import timezone

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.core.database import get_db, utc_now
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.core.security import get_current_user, require_roles
from app.models.cases import Case
from app.models.engagement import Payment
from app.models.enums import UserRole
from app.models.users import User
from app.routers.cases import can_view_case
from app.schemas.payments import (
    CasePaymentsResponse,
    MockGatewayPayRequest,
    MockGatewayPayResponse,
    OnSpotPaymentRequest,
    PaymentDetailResponse,
    PaymentInitiateRequest,
    PaymentInitiateResponse,
    PublicOptOutResponse,
    PublicPaymentLinkResponse,
    PublicPaymentStatusResponse,
    ReceiptResponse,
)
from app.services.payments import (
    PaymentError,
    build_receipt_response,
    get_case_payment_totals,
    get_public_payment_link,
    get_public_payment_status,
    get_public_receipt_by_token,
    initiate_link_payment,
    initiate_on_spot_payment,
    opt_out_by_payment_link,
    process_gateway_webhook,
    serialize_payment_detail,
    sign_webhook_payload,
)

router = APIRouter()


def _can_access_payment(db: Session, current_user: User, case: Case) -> bool:
    if current_user.role == UserRole.AGENT:
        return case.assigned_agent_id == current_user.id
    return can_view_case(db, current_user, case)


@router.get("/pay/{token}", response_model=PublicPaymentLinkResponse, tags=["payments-public"])
def read_public_payment_link(
    token: str,
    db: Session = Depends(get_db),
) -> PublicPaymentLinkResponse:
    """Public borrower link preview (NO login): first name, amount due, status, and expiry only."""
    try:
        data = get_public_payment_link(db, token=token)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PublicPaymentLinkResponse(**data)


@router.post(
    "/pay/{token}/initiate",
    response_model=PaymentInitiateResponse,
    tags=["payments-public"],
)
def initiate_public_payment(
    token: str,
    request: Request,
    payload: PaymentInitiateRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaymentInitiateResponse:
    """Create (or return existing) INITIATED payment for a valid one-time payment link."""
    client_ip = extract_client_ip(request, settings)
    enforce_rate_limit(key=f"pay:initiate:{client_ip}", limit=20, window_seconds=60)
    req = payload or PaymentInitiateRequest()
    try:
        data = initiate_link_payment(
            db,
            token=token,
            amount=req.amount,
            idempotency_key=idempotency_key,
        )
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PaymentInitiateResponse(**data)


@router.get(
    "/pay/{token}/payments/{payment_id}",
    response_model=PublicPaymentStatusResponse,
    tags=["payments-public"],
)
def read_public_payment_status(
    token: str,
    payment_id: int,
    db: Session = Depends(get_db),
) -> PublicPaymentStatusResponse:
    """Poll confirmation status for a payment initiated via this token (no PII)."""
    try:
        data = get_public_payment_status(db, token=token, payment_id=payment_id)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PublicPaymentStatusResponse(**data)


@router.get("/pay/{token}/receipt", response_model=ReceiptResponse, tags=["payments-public"])
def read_public_payment_receipt(
    token: str,
    db: Session = Depends(get_db),
) -> ReceiptResponse:
    """Return the MOCK receipt for a payment link once a payment is CONFIRMED."""
    try:
        data = get_public_receipt_by_token(db, token=token)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ReceiptResponse(**data)


@router.post("/pay/{token}/opt-out", response_model=PublicOptOutResponse, tags=["payments-public"])
def opt_out_public_payment_link(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PublicOptOutResponse:
    """Stop digital reminder messages for the borrower tied to a valid, unused payment link."""
    client_ip = extract_client_ip(request, settings)
    enforce_rate_limit(key=f"pay:optout:{client_ip}", limit=20, window_seconds=60)
    try:
        data = opt_out_by_payment_link(db, token=token)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PublicOptOutResponse(**data)


@router.post(
    "/cases/{case_id}/payments",
    response_model=PaymentInitiateResponse,
    tags=["payments"],
)
def create_on_spot_payment(
    case_id: int,
    payload: OnSpotPaymentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> PaymentInitiateResponse:
    """Initiate an ON_SPOT payment for the agent's own case (Idempotency-Key required)."""
    try:
        data = initiate_on_spot_payment(
            db,
            case_id=case_id,
            agent=current_user,
            amount=payload.amount,
            idempotency_key=idempotency_key,
        )
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PaymentInitiateResponse(**data)


@router.get(
    "/cases/{case_id}/payments",
    response_model=CasePaymentsResponse,
    tags=["payments"],
)
def read_case_payments(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CasePaymentsResponse:
    """List payments and remaining balance for a visible case."""
    case = (
        db.query(Case)
        .options(joinedload(Case.account))
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not _can_access_payment(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view payments for this case.",
        )

    totals = get_case_payment_totals(db, case)
    rows = (
        db.query(Payment)
        .filter(Payment.case_id == case_id)
        .order_by(Payment.id.desc())
        .all()
    )
    return CasePaymentsResponse(
        case_id=case_id,
        amount_paid=totals["amount_paid"],
        amount_due=totals["amount_due"],
        payment_summary=totals["payment_summary"],
        items=[
            PaymentDetailResponse(**serialize_payment_detail(db, row))
            for row in rows
        ],
    )


@router.get("/payments/{payment_id}", response_model=PaymentDetailResponse, tags=["payments"])
def read_payment_status(
    payment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaymentDetailResponse:
    """Return status snapshot for one payment (managers in scope or the case's agent)."""
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")
    case = db.get(Case, payment.case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not _can_access_payment(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view this payment.",
        )
    return PaymentDetailResponse(**serialize_payment_detail(db, payment))


@router.get("/payments/{payment_id}/receipt", response_model=ReceiptResponse, tags=["payments"])
def read_payment_receipt(
    payment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReceiptResponse:
    """Return the MOCK receipt for a CONFIRMED payment (managers in scope or case's agent)."""
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")
    case = db.get(Case, payment.case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not _can_access_payment(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view this receipt.",
        )
    try:
        data = build_receipt_response(db, payment=payment)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ReceiptResponse(**data)


@router.post(
    "/mock-gateway/pay",
    response_model=MockGatewayPayResponse,
    tags=["mock-gateway"],
)
async def mock_gateway_pay(
    payload: MockGatewayPayRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MockGatewayPayResponse:
    """MOCK ONLY (disabled in production): signs and dispatches a real webhook to /webhooks/gateway."""
    if settings.is_production:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    webhook_secret = settings.gateway_webhook_secret.strip()
    if not webhook_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GATEWAY_WEBHOOK_SECRET is not configured.",
        )

    payment = (
        db.query(Payment)
        .filter(Payment.gateway_reference == payload.gateway_reference.strip())
        .first()
    )
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment reference not found.")

    event_amount = payload.amount if payload.amount is not None else payment.amount
    gateway_ref = payment.gateway_reference or payload.gateway_reference.strip()
    # Close read snapshot before invoking /webhooks/gateway so the webhook runs its own transaction.
    db.close()

    event_body = {
        "gateway_reference": gateway_ref,
        "outcome": payload.outcome,
        "amount": str(event_amount),
        "timestamp": utc_now().astimezone(timezone.utc).isoformat(),
        "is_mock": True,
    }
    raw_body = json.dumps(event_body, separators=(",", ":")).encode("utf-8")
    signature = sign_webhook_payload(raw_body, webhook_secret)

    # Dispatch through the real ASGI route so headers, HMAC check, and DB transaction all execute.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=request.app),
        base_url="http://mock-gateway.internal",
    ) as client:
        webhook_resp = await client.post(
            "/webhooks/gateway",
            content=raw_body,
            headers={
                "Content-Type": "application/json",
                "X-Gateway-Signature": signature,
            },
        )

    try:
        parsed_body = webhook_resp.json()
    except ValueError:
        parsed_body = {"detail": webhook_resp.text}

    return MockGatewayPayResponse(
        gateway_reference=gateway_ref,
        webhook_status_code=webhook_resp.status_code,
        webhook_response=parsed_body,
        is_mock=True,
    )


@router.post("/webhooks/gateway", tags=["webhooks"])
async def gateway_webhook(
    request: Request,
    x_gateway_signature: str | None = Header(default=None, alias="X-Gateway-Signature"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Verify HMAC-SHA256 signature and confirm/fail payment inside one database transaction."""
    raw_body = await request.body()
    try:
        return process_gateway_webhook(
            db,
            raw_body=raw_body,
            signature=x_gateway_signature,
            settings=settings,
        )
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
