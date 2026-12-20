"""Promise-to-pay tracking, idempotent broken-promise escalation, and manager acknowledgement.

Invariant: NO promise or escalation action may ever mark a Case PAID or CLOSED.
Only a CONFIRMED payment via mark_case_paid_or_closed() can settle a case.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.database import utc_now
from app.core.security import get_visible_user_ids
from app.models.cases import Case
from app.models.engagement import Payment, Promise, Visit
from app.models.enums import (
    CaseStatus,
    EscalationAction,
    PaymentStatus,
    PromiseStatus,
    UserRole,
)
from app.models.governance import AuditLog, ConfigSetting
from app.models.users import LoanAccount, User
from app.services.audit import log_action
from app.services.payments import get_case_payment_totals
from app.services.scoring import (
    calculate_risk_score,
    get_active_model_version,
    get_score_band,
    load_active_scoring_weights,
    record_risk_score,
)
from app.utils.masking import mask_account, mask_phone
from app.utils.offline import (
    find_existing_by_client_action_id,
    is_recorded_offline,
    normalize_client_action_id,
    normalize_utc,
)

logger = logging.getLogger("recoveriq.promises")

DEFAULT_PROMISE_MAX_DAYS = 14
DEFAULT_PROMISE_GRACE_HOURS = 24
DEFAULT_PROMISE_CHECK_MINUTES = 15
DEFAULT_TIMEZONE = "Asia/Kolkata"
ESCALATED_NEXT_ACTION = "ESCALATED_TO_MANAGER"
_TWO_PLACES = Decimal("0.01")


class PromiseError(ValueError):
    """Domain error carrying an HTTP status code for promise and escalation routes."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _get_config_str(session: Session, key: str, default: str) -> str:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == key).first()
    if row is None or not str(row[0]).strip():
        return default
    return str(row[0]).strip()


def _get_config_int(session: Session, key: str, default: int, *, minimum: int = 0) -> int:
    raw = _get_config_str(session, key, str(default))
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def get_promise_timezone(session: Session) -> ZoneInfo:
    """Return configured timezone (default Asia/Kolkata)."""
    tz_name = _get_config_str(session, "timezone", DEFAULT_TIMEZONE)
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def get_promise_max_days(session: Session) -> int:
    """Return maximum allowed promise horizon in days from config_settings."""
    return _get_config_int(session, "promise_max_days", DEFAULT_PROMISE_MAX_DAYS, minimum=0)


def get_promise_grace_hours(session: Session) -> int:
    """Return grace period in hours after end of promised_date from config_settings."""
    return _get_config_int(session, "promise_grace_hours", DEFAULT_PROMISE_GRACE_HOURS, minimum=0)


def get_promise_check_minutes(session: Session) -> int:
    """Return periodic promise-check interval in minutes from config_settings."""
    return _get_config_int(
        session,
        "promise_check_minutes",
        DEFAULT_PROMISE_CHECK_MINUTES,
        minimum=1,
    )


def resolve_check_time(
    *,
    at: datetime | None,
    settings: Settings,
    tz: ZoneInfo,
) -> datetime:
    """Resolve check evaluation timestamp in UTC; allow `at` override ONLY outside production."""
    if at is None:
        return utc_now()
    if settings.is_production:
        raise PromiseError(403, "Timestamp override 'at' is disabled in production.")
    if at.tzinfo is None:
        return at.replace(tzinfo=tz).astimezone(timezone.utc)
    return at.astimezone(timezone.utc)


def compute_grace_deadline_utc(
    promised_date: date,
    *,
    grace_hours: int,
    tz: ZoneInfo,
) -> datetime:
    """Return UTC timestamp for end of promised_date (local midnight next day) + grace_hours."""
    end_of_day_local = datetime.combine(promised_date + timedelta(days=1), time(0, 0), tzinfo=tz)
    return (end_of_day_local + timedelta(hours=grace_hours)).astimezone(timezone.utc)


def resolve_escalation_manager(session: Session, case: Case) -> User | None:
    """Pick the assigned agent's manager_id (L2), falling back to the first active L1 manager."""
    agent: User | None = None
    if case.assigned_agent_id is not None:
        agent = session.get(User, case.assigned_agent_id)
    if agent is not None and agent.manager_id is not None:
        manager = session.get(User, agent.manager_id)
        if manager is not None and manager.is_active:
            return manager

    return (
        session.query(User)
        .filter(User.role == UserRole.L1_MANAGER, User.is_active.is_(True))
        .order_by(User.id.asc())
        .first()
    )


def _restore_active_case_status(session: Session, case: Case) -> CaseStatus:
    """Return ASSIGNED or IN_PROGRESS based on whether any field visit exists (never PAID/CLOSED)."""
    has_visit = (
        session.query(Visit.id).filter(Visit.case_id == case.id).first() is not None
    )
    return CaseStatus.IN_PROGRESS if has_visit else CaseStatus.ASSIGNED


def _quantize(value: Decimal | str | int | float) -> Decimal:
    return Decimal(str(value)).quantize(_TWO_PLACES)


def _serialize_promise(
    promise: Promise,
    *,
    case: Case | None = None,
    mask_pii: bool = True,
    duplicate: bool = False,
) -> dict[str, Any]:
    target_case = case or promise.case
    account = target_case.account if target_case else None
    borrower = account.borrower if account else None
    phone = mask_phone(borrower.phone) if (borrower and mask_pii) else (borrower.phone if borrower else None)
    return {
        "id": promise.id,
        "case_id": promise.case_id,
        "promised_date": promise.promised_date,
        "promised_amount": _quantize(promise.promised_amount),
        "note": promise.note,
        "status": promise.status,
        "cancel_reason": promise.cancel_reason,
        "escalated_to": promise.escalated_to,
        "escalated_to_username": (
            promise.escalation_owner.username if promise.escalation_owner else None
        ),
        "created_by": promise.created_by,
        "created_by_username": promise.creator.username if promise.creator else None,
        "created_at": promise.created_at,
        "resolved_at": promise.resolved_at,
        "case_status": target_case.status if target_case else None,
        "next_action": target_case.next_action if target_case else None,
        "risk_score": target_case.risk_score if target_case else None,
        "borrower_name": borrower.full_name if borrower else None,
        "phone": phone,
        "client_action_id": promise.client_action_id,
        "captured_at": promise.captured_at,
        "recorded_offline": is_recorded_offline(promise.captured_at, promise.created_at),
        "duplicate": duplicate,
    }


def _load_promise_full(session: Session, promise_id: int) -> Promise:
    return (
        session.query(Promise)
        .options(
            joinedload(Promise.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Promise.creator),
            joinedload(Promise.escalation_owner),
        )
        .filter(Promise.id == promise_id)
        .one()
    )


def create_promise(
    session: Session,
    *,
    case_id: int,
    agent: User,
    promised_date: date,
    promised_amount: Decimal,
    note: str | None,
    client_action_id: str | None = None,
    captured_at: datetime | None = None,
) -> dict[str, Any]:
    """Create a single OPEN promise for the agent's own case and move status to PROMISE_MADE."""
    case = (
        session.query(Case)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise PromiseError(404, "Case not found.")
    if case.assigned_agent_id != agent.id:
        raise PromiseError(403, "You can only record promises on cases assigned to you.")

    try:
        action_id = normalize_client_action_id(client_action_id)
    except ValueError as exc:
        raise PromiseError(400, str(exc)) from exc
    captured_utc = normalize_utc(captured_at)

    # Check idempotency BEFORE status/open-promise/date checks so safe retries succeed.
    if action_id:
        existing = find_existing_by_client_action_id(session, Promise, action_id)
        if existing is not None:
            if existing.case_id == case.id and existing.created_by == agent.id:
                return _serialize_promise(_load_promise_full(session, existing.id), duplicate=True)
            raise PromiseError(409, "This client_action_id is already used by another record.")

    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise PromiseError(409, f"Cannot record a promise on a {case.status.value} case.")
    if case.status == CaseStatus.DISPUTED:
        raise PromiseError(
            409,
            "Cannot record a promise while the case is DISPUTED. Resolve the dispute first.",
        )

    existing_open = (
        session.query(Promise)
        .filter(Promise.case_id == case.id, Promise.status == PromiseStatus.OPEN)
        .first()
    )
    if existing_open is not None:
        raise PromiseError(
            409,
            f"This case already has an OPEN promise (#{existing_open.id} due {existing_open.promised_date.isoformat()}). Cancel it first before recording a new promise.",
        )

    tz = get_promise_timezone(session)
    max_days = get_promise_max_days(session)
    local_today = utc_now().astimezone(tz).date()
    max_date = local_today + timedelta(days=max_days)

    if promised_date < local_today:
        raise PromiseError(
            400,
            f"Promised date must be today ({local_today.isoformat()}) or later.",
        )
    if promised_date > max_date:
        raise PromiseError(
            400,
            f"Promised date must be within {max_days} days (on or before {max_date.isoformat()}).",
        )

    totals = get_case_payment_totals(session, case)
    amount_due = totals["amount_due"]
    if amount_due <= Decimal("0.00"):
        raise PromiseError(409, "No remaining amount is due on this case.")

    amount = _quantize(promised_amount)
    if amount <= Decimal("0.00"):
        raise PromiseError(400, "Promised amount must be greater than zero.")
    if amount > amount_due:
        raise PromiseError(
            400,
            f"Promised amount (Rs {amount:.2f}) cannot exceed amount still due (Rs {amount_due:.2f}).",
        )

    now = utc_now()
    recorded_offline = is_recorded_offline(captured_utc, now)
    status_before = case.status
    promise = Promise(
        case_id=case.id,
        promised_date=promised_date,
        promised_amount=amount,
        note=note,
        status=PromiseStatus.OPEN,
        created_by=agent.id,
        created_at=now,
        client_action_id=action_id,
        captured_at=captured_utc,
    )
    session.add(promise)

    case.status = CaseStatus.PROMISE_MADE
    case.updated_at = now

    try:
        session.flush()
        log_action(
            session,
            action="PROMISE_CREATED",
            entity_type="promise",
            entity_id=str(promise.id),
            actor_id=agent.id,
            actor_role=agent.role.value,
            details={
                "case_id": case.id,
                "promise_id": promise.id,
                "promised_date": promised_date.isoformat(),
                "promised_amount": str(amount),
                "status_before": status_before.value,
                "status_after": case.status.value,
                "recorded_offline": recorded_offline,
            },
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if action_id:
            existing = find_existing_by_client_action_id(session, Promise, action_id)
            if existing is not None:
                if existing.case_id == case.id and existing.created_by == agent.id:
                    return _serialize_promise(
                        _load_promise_full(session, existing.id), duplicate=True
                    )
                raise PromiseError(
                    409, "This client_action_id is already used by another record."
                ) from exc
        raise

    session.refresh(promise)
    return _serialize_promise(_load_promise_full(session, promise.id), duplicate=False)


def cancel_promise(
    session: Session,
    *,
    promise_id: int,
    actor: User,
    reason: str,
) -> dict[str, Any]:
    """Cancel an OPEN promise with a required reason and restore active case status."""
    clean_reason = reason.strip()
    if not clean_reason:
        raise PromiseError(400, "Cancellation reason is required.")

    promise = (
        session.query(Promise)
        .options(
            joinedload(Promise.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Promise.creator),
            joinedload(Promise.escalation_owner),
        )
        .filter(Promise.id == promise_id)
        .first()
    )
    if promise is None:
        raise PromiseError(404, "Promise not found.")

    case = promise.case
    if actor.role == UserRole.AGENT:
        if case.assigned_agent_id != actor.id:
            raise PromiseError(403, "You can only cancel promises on cases assigned to you.")
    elif actor.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, actor)
        if case.assigned_agent_id is not None and case.assigned_agent_id not in visible_ids:
            raise PromiseError(403, "You are not authorized to cancel this promise.")

    if promise.status != PromiseStatus.OPEN:
        raise PromiseError(409, f"Only an OPEN promise can be cancelled (current status: {promise.status.value}).")

    now = utc_now()
    status_before = case.status
    promise.status = PromiseStatus.CANCELLED
    promise.cancel_reason = clean_reason
    promise.resolved_at = now

    if case.status == CaseStatus.PROMISE_MADE:
        case.status = _restore_active_case_status(session, case)
        case.updated_at = now

    session.flush()
    log_action(
        session,
        action="PROMISE_CANCELLED",
        entity_type="promise",
        entity_id=str(promise.id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "case_id": case.id,
            "promise_id": promise.id,
            "reason": clean_reason,
            "status_before": status_before.value,
            "status_after": case.status.value,
        },
    )
    session.commit()
    return _serialize_promise(promise, case=case)


def _sum_confirmed_payments(
    session: Session,
    *,
    case_id: int,
    since_utc: datetime | None,
    until_utc: datetime,
) -> Decimal:
    query = session.query(func.coalesce(func.sum(Payment.amount), 0)).filter(
        Payment.case_id == case_id,
        Payment.status == PaymentStatus.CONFIRMED,
        Payment.confirmed_at.is_not(None),
        Payment.confirmed_at <= until_utc,
    )
    if since_utc is not None:
        query = query.filter(Payment.confirmed_at >= since_utc)
    return _quantize(query.scalar() or 0)


def check_promises(
    session: Session,
    *,
    now: datetime | None = None,
    scope_user_ids: set[int] | None = None,
    actor: User | None = None,
) -> dict[str, Any]:
    """Evaluate all OPEN promises in scope using one idempotent DB transaction per promise."""
    eval_utc = now or utc_now()
    if eval_utc.tzinfo is None:
        eval_utc = eval_utc.replace(tzinfo=timezone.utc)
    else:
        eval_utc = eval_utc.astimezone(timezone.utc)

    tz = get_promise_timezone(session)
    grace_hours = get_promise_grace_hours(session)
    eval_local_date = eval_utc.astimezone(tz).date()

    id_query = (
        session.query(Promise.id)
        .join(Case, Promise.case_id == Case.id)
        .filter(Promise.status == PromiseStatus.OPEN)
    )
    if scope_user_ids is not None:
        if not scope_user_ids:
            return {
                "evaluated_at": eval_utc,
                "checked": 0,
                "kept": 0,
                "broken": 0,
                "still_open": 0,
                "escalations": [],
            }
        id_query = id_query.filter(
            or_(
                Case.assigned_agent_id.in_(scope_user_ids),
                Case.assigned_agent_id.is_(None),
            )
        )
    open_ids = [int(row[0]) for row in id_query.order_by(Promise.id.asc()).all()]
    # Release read snapshot so each promise runs in its own isolated transaction.
    session.rollback()

    actor_id = actor.id if actor is not None else None
    actor_role = actor.role.value if actor is not None else "SYSTEM_SCHEDULER"

    kept_count = 0
    broken_count = 0
    still_open_count = 0
    escalations: list[dict[str, Any]] = []

    for promise_id in open_ids:
        promise = (
            session.query(Promise)
            .options(joinedload(Promise.case).joinedload(Case.account))
            .filter(Promise.id == promise_id)
            .first()
        )
        if promise is None or promise.status != PromiseStatus.OPEN:
            session.rollback()
            continue

        case = promise.case
        account = case.account
        deadline_utc = compute_grace_deadline_utc(
            promise.promised_date,
            grace_hours=grace_hours,
            tz=tz,
        )
        promise_created = promise.created_at or datetime.combine(
            promise.promised_date,
            time(0, 0),
            tzinfo=tz,
        ).astimezone(timezone.utc)

        paid_after_promise = _sum_confirmed_payments(
            session,
            case_id=case.id,
            since_utc=promise_created,
            until_utc=deadline_utc,
        )
        total_paid_by_deadline = _sum_confirmed_payments(
            session,
            case_id=case.id,
            since_utc=None,
            until_utc=deadline_utc,
        )
        original_due = _quantize(account.overdue_amount)
        promised_amt = _quantize(promise.promised_amount)
        is_kept = paid_after_promise >= promised_amt or (
            original_due > Decimal("0.00") and total_paid_by_deadline >= original_due
        )

        if is_kept:
            # Atomic conditional transition guarantees idempotency across repeated/concurrent checks.
            claimed = (
                session.query(Promise)
                .filter(Promise.id == promise_id, Promise.status == PromiseStatus.OPEN)
                .update(
                    {
                        Promise.status: PromiseStatus.KEPT,
                        Promise.resolved_at: eval_utc,
                    },
                    synchronize_session=False,
                )
            )
            if claimed != 1:
                session.rollback()
                continue

            session.refresh(promise)
            case = session.get(Case, promise.case_id)
            assert case is not None
            # KEPT never changes the case to PAID or CLOSED; only CONFIRMED payments do.
            if case.status == CaseStatus.PROMISE_MADE:
                case.status = _restore_active_case_status(session, case)
                case.updated_at = eval_utc
            session.flush()

            log_action(
                session,
                action="PROMISE_KEPT",
                entity_type="promise",
                entity_id=str(promise_id),
                actor_id=actor_id,
                actor_role=actor_role,
                details={
                    "case_id": case.id,
                    "promise_id": promise_id,
                    "promised_amount": str(promised_amt),
                    "covered_after_promise": str(paid_after_promise),
                    "total_paid_by_deadline": str(total_paid_by_deadline),
                    "case_status": case.status.value,
                },
            )
            session.commit()
            kept_count += 1
            continue

        if eval_utc <= deadline_utc:
            session.rollback()
            still_open_count += 1
            continue

        # Grace period has expired without coverage -> mark BROKEN & escalate in one transaction.
        manager = resolve_escalation_manager(session, case)
        manager_id = manager.id if manager is not None else None

        claimed = (
            session.query(Promise)
            .filter(Promise.id == promise_id, Promise.status == PromiseStatus.OPEN)
            .update(
                {
                    Promise.status: PromiseStatus.BROKEN,
                    Promise.escalated_to: manager_id,
                    Promise.resolved_at: eval_utc,
                },
                synchronize_session=False,
            )
        )
        if claimed != 1:
            session.rollback()
            continue

        session.refresh(promise)
        case = (
            session.query(Case)
            .options(joinedload(Case.account))
            .filter(Case.id == promise.case_id)
            .one()
        )
        account = case.account

        score_before = case.risk_score
        account.broken_promises = int(account.broken_promises or 0) + 1
        session.flush()

        active_weights = load_active_scoring_weights(session)
        active_model_version = get_active_model_version(session)
        score_result = calculate_risk_score(
            dpd=account.dpd,
            missed_emis=account.missed_emis,
            overdue_amount=account.overdue_amount,
            broken_promises=account.broken_promises,
            last_payment_date=account.last_payment_date,
            reference_date=eval_local_date,
            weights=active_weights,
        )
        score_entry = record_risk_score(
            session,
            case=case,
            score_result=score_result,
            model_version=active_model_version,
        )

        status_before = case.status
        case.next_action = ESCALATED_NEXT_ACTION
        case.next_action_note = None
        if case.status not in (CaseStatus.DISPUTED, CaseStatus.PAID, CaseStatus.CLOSED):
            case.status = _restore_active_case_status(session, case)
        case.updated_at = eval_utc
        session.flush()

        log_action(
            session,
            action="PROMISE_BROKEN",
            entity_type="promise",
            entity_id=str(promise_id),
            actor_id=actor_id,
            actor_role=actor_role,
            details={
                "case_id": case.id,
                "promise_id": promise_id,
                "promised_date": promise.promised_date.isoformat(),
                "promised_amount": str(promised_amt),
                "broken_promises_count": account.broken_promises,
                "score_before": score_before,
                "score_after": score_entry.score,
                "risk_score_id": score_entry.id,
                "grace_hours": grace_hours,
            },
        )
        log_action(
            session,
            action="PROMISE_ESCALATED",
            entity_type="case",
            entity_id=str(case.id),
            actor_id=actor_id,
            actor_role=actor_role,
            details={
                "case_id": case.id,
                "promise_id": promise_id,
                "escalated_to_id": manager_id,
                "status_before": status_before.value,
                "status_after": case.status.value,
                "next_action": case.next_action,
            },
        )
        session.commit()
        broken_count += 1
        escalations.append(
            {
                "case_id": case.id,
                "promise_id": promise_id,
                "escalated_to": manager_id,
                "escalated_to_username": manager.username if manager else None,
                "score_before": score_before,
                "score_after": score_entry.score,
                "broken_promises": account.broken_promises,
                "case_status": case.status,
                "next_action": case.next_action,
            }
        )

    return {
        "evaluated_at": eval_utc,
        "checked": len(open_ids),
        "kept": kept_count,
        "broken": broken_count,
        "still_open": still_open_count,
        "escalations": escalations,
    }


def list_promises(
    session: Session,
    *,
    current_user: User,
    status_filter: PromiseStatus | None = None,
    due_before: date | None = None,
    case_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """Return paginated role-scoped promises with optional status, due_before, and case filters."""
    query = (
        session.query(Promise)
        .join(Case, Promise.case_id == Case.id)
        .options(
            joinedload(Promise.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Promise.creator),
            joinedload(Promise.escalation_owner),
        )
    )
    if current_user.role == UserRole.AGENT:
        query = query.filter(Case.assigned_agent_id == current_user.id)
    elif current_user.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, current_user)
        query = query.filter(
            or_(
                Case.assigned_agent_id.in_(visible_ids),
                Case.assigned_agent_id.is_(None),
                Promise.escalated_to.in_(visible_ids),
            )
        )

    if status_filter is not None:
        query = query.filter(Promise.status == status_filter)
    if due_before is not None:
        query = query.filter(Promise.promised_date <= due_before)
    if case_id is not None:
        query = query.filter(Promise.case_id == case_id)

    total = query.count()
    rows = (
        query.order_by(Promise.promised_date.asc(), Promise.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [_serialize_promise(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def list_case_promises(session: Session, *, case_id: int) -> list[dict[str, Any]]:
    """Return all promises for a single visible case, newest first."""
    rows = (
        session.query(Promise)
        .options(
            joinedload(Promise.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Promise.creator),
            joinedload(Promise.escalation_owner),
        )
        .filter(Promise.case_id == case_id)
        .order_by(Promise.id.desc())
        .all()
    )
    return [_serialize_promise(row) for row in rows]


def list_escalations(
    session: Session,
    *,
    current_user: User,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """List broken-promise cases escalated to the caller or their team, newest first."""
    query = (
        session.query(Promise)
        .join(Case, Promise.case_id == Case.id)
        .options(
            joinedload(Promise.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Promise.case).joinedload(Case.assigned_agent),
            joinedload(Promise.escalation_owner),
        )
        .filter(Promise.status == PromiseStatus.BROKEN)
    )
    if current_user.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, current_user)
        query = query.filter(
            or_(
                Promise.escalated_to.in_(visible_ids),
                Case.assigned_agent_id.in_(visible_ids),
            )
        )

    rows = query.order_by(Promise.resolved_at.desc(), Promise.id.desc()).all()
    # Keep the newest broken promise per case.
    seen_cases: set[int] = set()
    unique_rows: list[Promise] = []
    for row in rows:
        if row.case_id in seen_cases:
            continue
        seen_cases.add(row.case_id)
        unique_rows.append(row)

    total = len(unique_rows)
    start = (page - 1) * page_size
    page_rows = unique_rows[start : start + page_size]

    case_ids = [row.case_id for row in page_rows]
    promise_ids = [str(row.id) for row in page_rows]
    score_audit_by_promise: dict[str, dict[str, Any]] = {}
    ack_audit_by_case: dict[str, AuditLog] = {}
    actor_ids: set[int] = set()

    if promise_ids:
        broken_logs = (
            session.query(AuditLog)
            .filter(
                AuditLog.action == "PROMISE_BROKEN",
                AuditLog.entity_id.in_(promise_ids),
            )
            .order_by(AuditLog.id.asc())
            .all()
        )
        for entry in broken_logs:
            if entry.entity_id and isinstance(entry.details, dict):
                score_audit_by_promise[entry.entity_id] = entry.details

    if case_ids:
        ack_logs = (
            session.query(AuditLog)
            .filter(
                AuditLog.action == "ESCALATION_ACKNOWLEDGED",
                AuditLog.entity_id.in_([str(cid) for cid in case_ids]),
            )
            .order_by(AuditLog.id.desc())
            .all()
        )
        for entry in ack_logs:
            if entry.entity_id and entry.entity_id not in ack_audit_by_case:
                ack_audit_by_case[entry.entity_id] = entry
                if entry.actor_id is not None:
                    actor_ids.add(int(entry.actor_id))

    actors_by_id: dict[int, User] = {}
    if actor_ids:
        actors_by_id = {
            u.id: u for u in session.query(User).filter(User.id.in_(actor_ids)).all()
        }

    items: list[dict[str, Any]] = []
    for row in page_rows:
        case = row.case
        account = case.account
        borrower = account.borrower
        amt = _quantize(row.promised_amount)
        reason = (
            f"Broken promise: Rs {amt:,.2f} due {row.promised_date.isoformat()} "
            "not covered within the grace period."
        )
        score_details = score_audit_by_promise.get(str(row.id), {})
        ack_entry = ack_audit_by_case.get(str(case.id))
        ack_actor = actors_by_id.get(ack_entry.actor_id) if ack_entry and ack_entry.actor_id else None
        ack_promise_id = (
            ack_entry.details.get("promise_id")
            if ack_entry and isinstance(ack_entry.details, dict)
            else None
        )
        if ack_entry is not None and ack_promise_id not in (None, row.id):
            ack_entry = None
            ack_actor = None

        items.append(
            {
                "case_id": case.id,
                "case_reference": f"CASE-{case.id:04d}",
                "masked_account": mask_account(account.account_number),
                "promise_id": row.id,
                "borrower_name": borrower.full_name,
                "phone": mask_phone(borrower.phone),
                "assigned_agent_id": case.assigned_agent_id,
                "assigned_agent_username": (
                    case.assigned_agent.username if case.assigned_agent else None
                ),
                "escalated_to": row.escalated_to,
                "escalated_to_username": (
                    row.escalation_owner.username if row.escalation_owner else None
                ),
                "promised_date": row.promised_date,
                "promised_amount": amt,
                "broken_promises": int(account.broken_promises or 0),
                "risk_score": case.risk_score,
                "score_before": score_details.get("score_before"),
                "score_after": score_details.get("score_after", case.risk_score),
                "score_band": get_score_band(case.risk_score) if case.risk_score is not None else None,
                "case_status": case.status,
                "reason": reason,
                "next_action": case.next_action or ESCALATED_NEXT_ACTION,
                "next_action_note": case.next_action_note,
                "escalated_at": row.resolved_at,
                "acknowledged_by": ack_actor.username if ack_actor else None,
                "acknowledged_by_name": ack_actor.full_name if ack_actor else None,
                "acknowledged_at": ack_entry.created_at if ack_entry else None,
            }
        )
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def acknowledge_escalation(
    session: Session,
    *,
    case_id: int,
    manager: User,
    next_action: EscalationAction,
    note: str,
) -> dict[str, Any]:
    """Record a manager's next action on a broken-promise escalated case (never changes payment status)."""
    clean_note = note.strip()
    if not clean_note:
        raise PromiseError(400, "Acknowledgement note is required.")

    case = session.get(Case, case_id)
    if case is None:
        raise PromiseError(404, "Case not found.")

    latest_broken = (
        session.query(Promise)
        .filter(Promise.case_id == case.id, Promise.status == PromiseStatus.BROKEN)
        .order_by(Promise.resolved_at.desc(), Promise.id.desc())
        .first()
    )
    if latest_broken is None:
        raise PromiseError(409, "This case has no broken-promise escalation to acknowledge.")

    if manager.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, manager)
        in_scope = (
            (latest_broken.escalated_to is not None and latest_broken.escalated_to in visible_ids)
            or (case.assigned_agent_id is not None and case.assigned_agent_id in visible_ids)
        )
        if not in_scope:
            raise PromiseError(403, "You are not authorized to acknowledge this escalation.")

    now = utc_now()
    case.next_action = next_action.value
    case.next_action_note = clean_note
    case.updated_at = now
    session.flush()

    log_action(
        session,
        action="ESCALATION_ACKNOWLEDGED",
        entity_type="case",
        entity_id=str(case.id),
        actor_id=manager.id,
        actor_role=manager.role.value,
        details={
            "case_id": case.id,
            "promise_id": latest_broken.id,
            "next_action": next_action.value,
            "case_status": case.status.value,
        },
    )
    session.commit()
    return {
        "case_id": case.id,
        "promise_id": latest_broken.id,
        "next_action": case.next_action,
        "note": case.next_action_note,
        "case_status": case.status,
        "acknowledged_by": manager.username,
        "acknowledged_at": now,
    }
