"""Services for payment links, idempotent payments, HMAC-verified webhooks, and MOCK receipts.

Invariant: a Case is marked PAID or CLOSED ONLY inside process_gateway_webhook() after verifying
an HMAC-SHA256 signed SUCCESS event, flushing the CONFIRMED Payment row, and confirming that
cumulative CONFIRMED payments cover the case's overdue amount.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.database import utc_now
from app.models.cases import Case, mark_case_paid_or_closed
from app.models.engagement import ContactAttempt, Payment, PaymentLink
from app.models.enums import (
    CaseStatus,
    ContactChannel,
    ContactStatus,
    PaymentMode,
    PaymentStatus,
)
from app.models.users import LoanAccount, User
from app.services.audit import log_action
from app.services.nudge_templates import render_receipt_message, resolve_template_language
from app.utils.masking import mask_account

logger = logging.getLogger("recoveriq.payments")

GENERIC_INVALID_LINK_MESSAGE = "Link not valid."
_TWO_PLACES = Decimal("0.01")


class PaymentError(ValueError):
    """Domain error carrying an HTTP status code for payment and webhook endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _quantize_money(value: Decimal | str | int | float) -> Decimal:
    try:
        dec = Decimal(str(value)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise PaymentError(400, "Payment amount must be a valid decimal number.") from exc
    return dec


def _first_name(full_name: str | None) -> str:
    cleaned = (full_name or "").strip()
    return cleaned.split()[0] if cleaned else "Customer"


def build_receipt_number(payment_id: int, confirmed_at: datetime) -> str:
    """Return a deterministic mock receipt number for a confirmed payment."""
    return f"RCPT-{confirmed_at.strftime('%Y%m%d')}-{payment_id:06d}"


def get_case_payment_totals(session: Session, case: Case) -> dict[str, Any]:
    """Compute original overdue amount, total CONFIRMED payments, remaining due, and summary."""
    confirmed_sum = (
        session.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(
            Payment.case_id == case.id,
            Payment.status == PaymentStatus.CONFIRMED,
        )
        .scalar()
    )
    original_amount = _quantize_money(case.account.overdue_amount)
    amount_paid = _quantize_money(confirmed_sum or 0)
    amount_due = max(Decimal("0.00"), original_amount - amount_paid).quantize(_TWO_PLACES)

    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED) or amount_due == Decimal("0.00"):
        summary = "PAID"
    elif amount_paid > Decimal("0.00"):
        summary = "PARTIALLY_PAID"
    else:
        summary = "UNPAID"

    return {
        "original_amount": original_amount,
        "amount_paid": amount_paid,
        "amount_due": amount_due,
        "payment_summary": summary,
    }


def _load_active_payment_link(session: Session, token: str) -> tuple[PaymentLink, Case, dict[str, Any]]:
    cleaned_token = (token or "").strip()
    if not cleaned_token:
        raise PaymentError(404, GENERIC_INVALID_LINK_MESSAGE)

    link = (
        session.query(PaymentLink)
        .options(
            joinedload(PaymentLink.case)
            .joinedload(Case.account)
            .joinedload(LoanAccount.borrower)
        )
        .filter(PaymentLink.token == cleaned_token)
        .first()
    )
    now = utc_now()
    if link is None or link.used_at is not None or link.expires_at <= now:
        raise PaymentError(404, GENERIC_INVALID_LINK_MESSAGE)

    case = link.case
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise PaymentError(404, GENERIC_INVALID_LINK_MESSAGE)

    totals = get_case_payment_totals(session, case)
    if totals["amount_due"] <= Decimal("0.00"):
        raise PaymentError(404, GENERIC_INVALID_LINK_MESSAGE)
    return link, case, totals


OPT_OUT_CONFIRMATION_MESSAGE = (
    "You will not receive more reminder messages. "
    "Your loan balance is unchanged and you can still pay with this link."
)


def get_public_payment_link(session: Session, *, token: str) -> dict[str, Any]:
    """Return minimal borrower-facing payment link metadata (first name only, zero PII)."""
    link, case, totals = _load_active_payment_link(session, token)
    return {
        "first_name": _first_name(case.account.borrower.full_name),
        "amount_due": totals["amount_due"],
        "original_amount": totals["original_amount"],
        "amount_paid": totals["amount_paid"],
        "status": "ACTIVE",
        "payment_summary": totals["payment_summary"],
        "expires_at": link.expires_at,
        "do_not_contact": bool(case.account.borrower.do_not_contact),
        "preferred_language": resolve_template_language(case.account.borrower.preferred_language),
        "is_mock": True,
        "demo_label": "Demo payment, no real money",
    }


def opt_out_by_payment_link(session: Session, *, token: str) -> dict[str, Any]:
    """Record borrower digital-reminder opt-out using a valid, unused payment link token."""
    link, case, _totals = _load_active_payment_link(session, token)
    borrower = case.account.borrower
    if not borrower.do_not_contact:
        borrower.do_not_contact = True
        borrower.do_not_contact_at = utc_now()
        borrower.do_not_contact_source = "BORROWER_LINK"
        log_action(
            session,
            action="BORROWER_OPTED_OUT",
            entity_type="BORROWER",
            entity_id=str(borrower.id),
            actor_id=None,
            actor_role="BORROWER_LINK",
            details={
                "borrower_id": borrower.id,
                "case_id": case.id,
                "payment_link_id": link.id,
                "source": "BORROWER_LINK",
            },
        )
        session.commit()
    return {
        "opted_out": True,
        "message": OPT_OUT_CONFIRMATION_MESSAGE,
    }


def _format_initiate_response(payment: Payment, *, include_case_id: bool) -> dict[str, Any]:
    return {
        "payment_id": payment.id,
        "case_id": payment.case_id if include_case_id else None,
        "amount": payment.amount,
        "mode": payment.mode,
        "status": payment.status,
        "idempotency_key": payment.idempotency_key,
        "gateway_reference": payment.gateway_reference or "",
        "is_mock": True,
        "checkout_label": "MOCK gateway checkout (no real money)",
    }


def _new_mock_gateway_ref() -> str:
    return f"MOCK-GW-{secrets.token_hex(6).upper()}"


def initiate_link_payment(
    session: Session,
    *,
    token: str,
    amount: Decimal | None,
    idempotency_key: str | None,
) -> dict[str, Any]:
    """Initiate an idempotent LINK payment from a valid borrower payment token."""
    cleaned_key = (idempotency_key or "").strip()
    if cleaned_key:
        if len(cleaned_key) > 128:
            raise PaymentError(400, "Idempotency-Key must be 128 characters or fewer.")
        existing = (
            session.query(Payment)
            .filter(Payment.idempotency_key == cleaned_key)
            .first()
        )
        if existing is not None:
            link_check = session.query(PaymentLink).filter(PaymentLink.token == token.strip()).first()
            if (
                link_check is None
                or existing.case_id != link_check.case_id
                or existing.payment_link_id != link_check.id
            ):
                raise PaymentError(
                    409,
                    "Idempotency-Key was already used for a different payment request.",
                )
            return _format_initiate_response(existing, include_case_id=False)

    link, case, totals = _load_active_payment_link(session, token)
    due = totals["amount_due"]
    req_amount = due if amount is None else _quantize_money(amount)
    if req_amount <= Decimal("0.00"):
        raise PaymentError(400, "Payment amount must be greater than zero.")
    if req_amount > due:
        raise PaymentError(
            400,
            f"Payment amount (Rs {req_amount:.2f}) exceeds remaining amount due (Rs {due:.2f}).",
        )

    final_key = cleaned_key or f"link-{uuid.uuid4().hex}"
    payment = Payment(
        case_id=case.id,
        payment_link_id=link.id,
        amount=req_amount,
        mode=PaymentMode.LINK,
        idempotency_key=final_key,
        gateway_reference=_new_mock_gateway_ref(),
        status=PaymentStatus.INITIATED,
    )
    session.add(payment)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        existing = session.query(Payment).filter(Payment.idempotency_key == final_key).first()
        if existing is not None and existing.payment_link_id == link.id:
            return _format_initiate_response(existing, include_case_id=False)
        raise PaymentError(409, "Could not create payment due to duplicate idempotency key.")

    log_action(
        session,
        action="PAYMENT_INITIATED",
        entity_type="payment",
        entity_id=str(payment.id),
        actor_id=None,
        actor_role="BORROWER_LINK",
        details={
            "case_id": case.id,
            "payment_id": payment.id,
            "payment_link_id": link.id,
            "mode": payment.mode.value,
            "amount": str(payment.amount),
            "gateway_reference": payment.gateway_reference,
            "is_mock": True,
        },
    )
    session.commit()
    return _format_initiate_response(payment, include_case_id=False)


def initiate_on_spot_payment(
    session: Session,
    *,
    case_id: int,
    agent: User,
    amount: Decimal,
    idempotency_key: str | None,
) -> dict[str, Any]:
    """Initiate an idempotent ON_SPOT payment for a case assigned to the logged-in agent."""
    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key:
        raise PaymentError(400, "Idempotency-Key header is required for on-spot payments.")
    if len(cleaned_key) > 128:
        raise PaymentError(400, "Idempotency-Key must be 128 characters or fewer.")

    case = (
        session.query(Case)
        .options(joinedload(Case.account))
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise PaymentError(404, "Case not found.")
    if case.assigned_agent_id != agent.id:
        raise PaymentError(403, "You can only collect payment on cases assigned to you.")

    existing = (
        session.query(Payment)
        .filter(Payment.idempotency_key == cleaned_key)
        .first()
    )
    if existing is not None:
        if existing.case_id != case.id:
            raise PaymentError(
                409,
                "Idempotency-Key was already used for a different case.",
            )
        return _format_initiate_response(existing, include_case_id=True)

    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise PaymentError(409, f"Case is already {case.status.value}.")

    totals = get_case_payment_totals(session, case)
    due = totals["amount_due"]
    if due <= Decimal("0.00"):
        raise PaymentError(409, "No remaining amount is due on this case.")

    req_amount = _quantize_money(amount)
    if req_amount <= Decimal("0.00"):
        raise PaymentError(400, "Payment amount must be greater than zero.")
    if req_amount > due:
        raise PaymentError(
            400,
            f"Payment amount (Rs {req_amount:.2f}) exceeds remaining amount due (Rs {due:.2f}).",
        )

    payment = Payment(
        case_id=case.id,
        payment_link_id=None,
        amount=req_amount,
        mode=PaymentMode.ON_SPOT,
        idempotency_key=cleaned_key,
        gateway_reference=_new_mock_gateway_ref(),
        status=PaymentStatus.INITIATED,
    )
    session.add(payment)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        existing = session.query(Payment).filter(Payment.idempotency_key == cleaned_key).first()
        if existing is not None and existing.case_id == case.id:
            return _format_initiate_response(existing, include_case_id=True)
        raise PaymentError(409, "Could not create payment due to duplicate idempotency key.")

    log_action(
        session,
        action="PAYMENT_INITIATED",
        entity_type="payment",
        entity_id=str(payment.id),
        actor_id=agent.id,
        actor_role=agent.role.value,
        details={
            "case_id": case.id,
            "payment_id": payment.id,
            "mode": payment.mode.value,
            "amount": str(payment.amount),
            "gateway_reference": payment.gateway_reference,
            "is_mock": True,
        },
    )
    session.commit()
    return _format_initiate_response(payment, include_case_id=True)


def sign_webhook_payload(raw_body: bytes, secret: str) -> str:
    """Compute hex HMAC-SHA256 signature for a webhook payload body."""
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_webhook_signature(raw_body: bytes, signature: str | None, secret: str) -> bool:
    """Verify HMAC-SHA256 webhook signature using constant-time hmac.compare_digest."""
    cleaned_secret = (secret or "").strip()
    cleaned_sig = (signature or "").strip()
    if not cleaned_secret or not cleaned_sig:
        return False
    if cleaned_sig.lower().startswith("sha256="):
        cleaned_sig = cleaned_sig[7:].strip()
    expected = sign_webhook_payload(raw_body, cleaned_secret)
    return hmac.compare_digest(expected.lower(), cleaned_sig.lower())


def _reject_webhook(
    session: Session,
    *,
    status_code: int,
    reason_code: str,
    message: str,
    entity_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    details: dict[str, Any] = {"reason": reason_code, "is_mock": True}
    if extra:
        details.update(extra)
    log_action(
        session,
        action="WEBHOOK_REJECTED",
        entity_type="webhook",
        entity_id=entity_id,
        actor_id=None,
        actor_role="GATEWAY_WEBHOOK",
        details=details,
    )
    session.commit()
    raise PaymentError(status_code, message)


def process_gateway_webhook(
    session: Session,
    *,
    raw_body: bytes,
    signature: str | None,
    settings: Settings,
) -> dict[str, Any]:
    """Verify HMAC signature and atomically process a gateway payment confirmation event."""
    webhook_secret = settings.gateway_webhook_secret.strip()
    if not webhook_secret:
        raise PaymentError(503, "GATEWAY_WEBHOOK_SECRET is not configured.")

    if not signature or not signature.strip():
        _reject_webhook(
            session,
            status_code=401,
            reason_code="missing_signature",
            message="Missing webhook signature.",
        )

    if not verify_webhook_signature(raw_body, signature, webhook_secret):
        _reject_webhook(
            session,
            status_code=401,
            reason_code="invalid_signature",
            message="Invalid webhook signature.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        _reject_webhook(
            session,
            status_code=400,
            reason_code="invalid_json",
            message="Webhook body must be valid JSON.",
        )

    if not isinstance(payload, dict):
        _reject_webhook(
            session,
            status_code=400,
            reason_code="invalid_payload",
            message="Webhook payload must be a JSON object.",
        )

    gateway_reference = str(payload.get("gateway_reference") or "").strip()
    outcome = str(payload.get("outcome") or "").strip().upper()
    if not gateway_reference:
        _reject_webhook(
            session,
            status_code=400,
            reason_code="missing_gateway_reference",
            message="Webhook payload must include gateway_reference.",
        )
    if outcome not in ("SUCCESS", "FAILED"):
        _reject_webhook(
            session,
            status_code=400,
            reason_code="invalid_outcome",
            message="Webhook outcome must be SUCCESS or FAILED.",
        )

    try:
        event_amount = _quantize_money(payload.get("amount"))
    except PaymentError:
        _reject_webhook(
            session,
            status_code=400,
            reason_code="invalid_amount",
            message="Webhook payload must include a valid numeric amount.",
        )

    # Lock row on databases that support SELECT ... FOR UPDATE (PostgreSQL); SQLite serializes writes.
    query = session.query(Payment).filter(Payment.gateway_reference == gateway_reference)
    if session.bind is not None and session.bind.dialect.name != "sqlite":
        query = query.with_for_update()
    payment = query.first()

    if payment is None:
        _reject_webhook(
            session,
            status_code=404,
            reason_code="unknown_gateway_reference",
            message="Payment reference not found.",
            extra={"gateway_reference": gateway_reference},
        )

    case = (
        session.query(Case)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(Case.id == payment.case_id)
        .first()
    )
    if case is None:
        _reject_webhook(
            session,
            status_code=404,
            reason_code="case_not_found",
            message="Associated case not found.",
            entity_id=str(payment.id),
        )

    # Idempotency: duplicate webhook for an already CONFIRMED payment returns 200 and changes nothing.
    if payment.status == PaymentStatus.CONFIRMED:
        totals = get_case_payment_totals(session, case)
        log_action(
            session,
            action="DUPLICATE_WEBHOOK_IGNORED",
            entity_type="payment",
            entity_id=str(payment.id),
            actor_id=None,
            actor_role="GATEWAY_WEBHOOK",
            details={
                "case_id": case.id,
                "payment_id": payment.id,
                "gateway_reference": gateway_reference,
                "outcome": outcome,
                "is_mock": True,
            },
        )
        session.commit()
        return {
            "status": "DUPLICATE_IGNORED",
            "payment_id": payment.id,
            "case_id": case.id,
            "case_status": case.status.value,
            "amount_paid": str(totals["amount_paid"]),
            "amount_due": str(totals["amount_due"]),
            "payment_summary": totals["payment_summary"],
            "message": "Payment already confirmed; no changes made.",
        }

    # Amount mismatch check before any state change.
    expected_amount = _quantize_money(payment.amount)
    if event_amount != expected_amount:
        _reject_webhook(
            session,
            status_code=400,
            reason_code="amount_mismatch",
            message="Webhook amount does not match initiated payment.",
            entity_id=str(payment.id),
            extra={
                "case_id": case.id,
                "payment_id": payment.id,
                "expected_amount": str(expected_amount),
                "received_amount": str(event_amount),
            },
        )

    if outcome == "FAILED":
        if payment.status == PaymentStatus.FAILED:
            totals = get_case_payment_totals(session, case)
            log_action(
                session,
                action="DUPLICATE_WEBHOOK_IGNORED",
                entity_type="payment",
                entity_id=str(payment.id),
                actor_id=None,
                actor_role="GATEWAY_WEBHOOK",
                details={
                    "case_id": case.id,
                    "payment_id": payment.id,
                    "gateway_reference": gateway_reference,
                    "outcome": outcome,
                    "is_mock": True,
                },
            )
            session.commit()
            return {
                "status": "DUPLICATE_IGNORED",
                "payment_id": payment.id,
                "case_id": case.id,
                "case_status": case.status.value,
                "amount_paid": str(totals["amount_paid"]),
                "amount_due": str(totals["amount_due"]),
                "payment_summary": totals["payment_summary"],
                "message": "Payment failure already recorded; no changes made.",
            }

        payment.status = PaymentStatus.FAILED
        session.flush()
        totals = get_case_payment_totals(session, case)
        log_action(
            session,
            action="PAYMENT_FAILED",
            entity_type="payment",
            entity_id=str(payment.id),
            actor_id=None,
            actor_role="GATEWAY_WEBHOOK",
            details={
                "case_id": case.id,
                "payment_id": payment.id,
                "mode": payment.mode.value,
                "amount": str(expected_amount),
                "gateway_reference": gateway_reference,
                "is_mock": True,
            },
        )
        session.commit()
        return {
            "status": PaymentStatus.FAILED.value,
            "payment_id": payment.id,
            "case_id": case.id,
            "case_status": case.status.value,
            "amount_paid": str(totals["amount_paid"]),
            "amount_due": str(totals["amount_due"]),
            "payment_summary": totals["payment_summary"],
            "message": "Payment failed; case status unchanged.",
        }

    # Prevent resurrecting a previously FAILED payment without a fresh initiation.
    if payment.status == PaymentStatus.FAILED:
        _reject_webhook(
            session,
            status_code=409,
            reason_code="payment_already_failed",
            message="Cannot confirm a payment that is already FAILED; initiate a new payment.",
            entity_id=str(payment.id),
            extra={"case_id": case.id, "payment_id": payment.id},
        )

    # SUCCESS path: confirm payment and flush BEFORE evaluating or updating the case.
    now = utc_now()
    payment.status = PaymentStatus.CONFIRMED
    payment.confirmed_at = now
    payment.gateway_reference = gateway_reference
    session.flush()

    totals = get_case_payment_totals(session, case)
    log_action(
        session,
        action="PAYMENT_CONFIRMED",
        entity_type="payment",
        entity_id=str(payment.id),
        actor_id=None,
        actor_role="GATEWAY_WEBHOOK",
        details={
            "case_id": case.id,
            "payment_id": payment.id,
            "mode": payment.mode.value,
            "amount": str(expected_amount),
            "total_confirmed": str(totals["amount_paid"]),
            "remaining_due": str(totals["amount_due"]),
            "gateway_reference": gateway_reference,
            "is_mock": True,
        },
    )

    if totals["amount_due"] == Decimal("0.00"):
        mark_case_paid_or_closed(session, case, CaseStatus.PAID, payment_id=payment.id)
        open_links = (
            session.query(PaymentLink)
            .filter(PaymentLink.case_id == case.id, PaymentLink.used_at.is_(None))
            .all()
        )
        for open_link in open_links:
            open_link.used_at = now
        payment_summary = "PAID"
    else:
        # Partial payment: case remains open, payment link(s) stay usable until fully covered or expired.
        payment_summary = "PARTIALLY_PAID"

    receipt_number = build_receipt_number(payment.id, now)
    masked_acc = mask_account(case.account.account_number)
    receipt_channel = (
        ContactChannel.WHATSAPP if payment.mode == PaymentMode.LINK else ContactChannel.SMS
    )
    receipt_lang = resolve_template_language(case.account.borrower.preferred_language)
    receipt_msg = render_receipt_message(
        borrower_name=case.account.borrower.full_name,
        receipt_number=receipt_number,
        amount=expected_amount,
        masked_account=masked_acc,
        language=receipt_lang,
    )
    receipt_attempt = ContactAttempt(
        case_id=case.id,
        channel=receipt_channel,
        status=ContactStatus.SENT,
        message=receipt_msg,
        language=receipt_lang,
        sent_at=now,
    )
    session.add(receipt_attempt)
    session.flush()
    logger.info(
        "[MOCK][RECEIPT][%s] case_id=%s payment_id=%s receipt=%s attempt_id=%s",
        receipt_channel.value,
        case.id,
        payment.id,
        receipt_number,
        receipt_attempt.id,
    )

    log_action(
        session,
        action="RECEIPT_ISSUED",
        entity_type="payment",
        entity_id=str(payment.id),
        actor_id=None,
        actor_role="SYSTEM_MOCK",
        details={
            "case_id": case.id,
            "payment_id": payment.id,
            "receipt_number": receipt_number,
            "masked_account": masked_acc,
            "amount": str(expected_amount),
            "channel": receipt_channel.value,
            "attempt_id": receipt_attempt.id,
            "is_mock": True,
        },
    )

    session.commit()
    return {
        "status": PaymentStatus.CONFIRMED.value,
        "payment_id": payment.id,
        "case_id": case.id,
        "case_status": case.status.value,
        "amount_paid": str(totals["amount_paid"]),
        "amount_due": str(totals["amount_due"]),
        "payment_summary": payment_summary,
        "receipt_number": receipt_number,
        "confirmed_at": now.isoformat(),
    }


def serialize_payment_detail(session: Session, payment: Payment) -> dict[str, Any]:
    """Return status snapshot and live case balance for an authenticated viewer."""
    case = (
        session.query(Case)
        .options(joinedload(Case.account))
        .filter(Case.id == payment.case_id)
        .one()
    )
    totals = get_case_payment_totals(session, case)
    return {
        "id": payment.id,
        "case_id": payment.case_id,
        "amount": payment.amount,
        "mode": payment.mode,
        "status": payment.status,
        "gateway_reference": payment.gateway_reference,
        "confirmed_at": payment.confirmed_at,
        "case_status": case.status,
        "amount_paid": totals["amount_paid"],
        "amount_due": totals["amount_due"],
        "payment_summary": totals["payment_summary"],
        "receipt_available": payment.status == PaymentStatus.CONFIRMED,
        "is_mock": True,
    }


def get_public_payment_status(session: Session, *, token: str, payment_id: int) -> dict[str, Any]:
    """Return minimal payment confirmation status for a payment initiated via this token."""
    cleaned_token = (token or "").strip()
    link = session.query(PaymentLink).filter(PaymentLink.token == cleaned_token).first()
    if link is None:
        raise PaymentError(404, GENERIC_INVALID_LINK_MESSAGE)

    payment = (
        session.query(Payment)
        .filter(Payment.id == payment_id, Payment.payment_link_id == link.id)
        .first()
    )
    if payment is None:
        raise PaymentError(404, GENERIC_INVALID_LINK_MESSAGE)

    case = (
        session.query(Case)
        .options(joinedload(Case.account))
        .filter(Case.id == payment.case_id)
        .one()
    )
    totals = get_case_payment_totals(session, case)
    return {
        "id": payment.id,
        "amount": payment.amount,
        "status": payment.status,
        "gateway_reference": payment.gateway_reference,
        "confirmed_at": payment.confirmed_at,
        "case_status": case.status,
        "amount_due": totals["amount_due"],
        "payment_summary": totals["payment_summary"],
        "receipt_available": payment.status == PaymentStatus.CONFIRMED,
        "is_mock": True,
    }


def build_receipt_response(session: Session, *, payment: Payment) -> dict[str, Any]:
    """Build a PII-free MOCK receipt for a CONFIRMED payment."""
    if payment.status != PaymentStatus.CONFIRMED or payment.confirmed_at is None:
        raise PaymentError(409, "Receipt is only available after the payment is CONFIRMED.")

    case = (
        session.query(Case)
        .options(joinedload(Case.account))
        .filter(Case.id == payment.case_id)
        .one()
    )
    totals = get_case_payment_totals(session, case)
    return {
        "receipt_number": build_receipt_number(payment.id, payment.confirmed_at),
        "payment_id": payment.id,
        "gateway_reference": payment.gateway_reference,
        "masked_account": mask_account(case.account.account_number),
        "amount": payment.amount,
        "amount_due_after": totals["amount_due"],
        "case_status": case.status,
        "payment_summary": totals["payment_summary"],
        "mode": payment.mode,
        "confirmed_at": payment.confirmed_at,
        "is_mock": True,
        "label": "MOCK RECEIPT - Demo payment, no real money",
    }


def get_public_receipt_by_token(session: Session, *, token: str) -> dict[str, Any]:
    """Return receipt for the latest CONFIRMED payment tied to the given link token."""
    cleaned_token = (token or "").strip()
    link = session.query(PaymentLink).filter(PaymentLink.token == cleaned_token).first()
    if link is None:
        raise PaymentError(404, GENERIC_INVALID_LINK_MESSAGE)

    payment = (
        session.query(Payment)
        .filter(
            Payment.payment_link_id == link.id,
            Payment.status == PaymentStatus.CONFIRMED,
        )
        .order_by(Payment.confirmed_at.desc(), Payment.id.desc())
        .first()
    )
    if payment is None:
        raise PaymentError(404, "Receipt is not available until payment is CONFIRMED.")
    return build_receipt_response(session, payment=payment)
