"""Case intake, ranked queue, and case detail routes (Module 3)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db, utc_now
from app.core.rate_limit import enforce_rate_limit
from app.core.security import (
    apply_org_case_scope,
    get_current_user,
    get_visible_user_ids,
    is_case_in_org_scope,
    require_roles,
)
from app.models.cases import Allocation, Case, RiskScore
from app.models.engagement import BorrowerNote, ContactAttempt, Dispute, Promise, Visit
from app.models.enums import CaseChannel, CaseStatus, UserRole
from app.models.governance import AuditLog
from app.models.users import Borrower, LoanAccount, User
from app.schemas.cases import (
    BorrowerMasked,
    CaseDetailResponse,
    CaseListItem,
    CaseListResponse,
    ContactPreferenceRequest,
    ContactPreferenceResponse,
    IntakeSummaryResponse,
    LoanAccountSummary,
    RevealContactRequest,
    RevealContactResponse,
    RiskScoreHistoryItem,
    ScoreOverrideItem,
    ScoreOverrideRequest,
)
from app.services.allocation import run_routing_and_allocation
from app.services.audit import log_action
from app.services.intake import IntakeFileError, process_case_intake_csv
from app.services.overrides import (
    OverrideError,
    create_score_override,
    effective_score_sql_expr,
    expire_stale_score_overrides,
    get_active_override_for_case,
    get_active_override_map,
    get_effective_score,
    load_users_for_overrides,
    revoke_score_override,
    serialize_override,
)
from app.services.payments import get_case_payment_totals
from app.services.scoring import get_score_band
from app.utils.masking import apply_masking, mask_account, mask_address, mask_email, mask_phone

router = APIRouter(prefix="/cases", tags=["cases"])

_CASE_REF_RE = re.compile(r"^(?:case[-\s#]*)?(\d+)$", re.IGNORECASE)
_MASKED_ACCOUNT_RE = re.compile(r"^x+[-_]?([a-z0-9]{1,8})$", re.IGNORECASE)


def format_case_reference(case_id: int) -> str:
    """Return a deterministic non-PII masked case reference (e.g. CASE-0001)."""
    return f"CASE-{case_id:04d}"


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _get_last_activity_map(db: Session, case_ids: list[int]) -> dict[int, datetime]:
    """Compute latest activity timestamp per case in batched queries (avoids N+1)."""
    latest: dict[int, datetime] = {}
    if not case_ids:
        return latest

    def _record(rows: list[tuple[int, datetime | None]]) -> None:
        for cid, ts in rows:
            utc_ts = _as_utc(ts)
            if utc_ts is None:
                continue
            prev = latest.get(int(cid))
            if prev is None or utc_ts > prev:
                latest[int(cid)] = utc_ts

    _record(
        db.query(RiskScore.case_id, func.max(RiskScore.created_at))
        .filter(RiskScore.case_id.in_(case_ids))
        .group_by(RiskScore.case_id)
        .all()
    )
    _record(
        db.query(Allocation.case_id, func.max(Allocation.created_at))
        .filter(Allocation.case_id.in_(case_ids))
        .group_by(Allocation.case_id)
        .all()
    )
    _record(
        db.query(Visit.case_id, func.max(Visit.checkin_time))
        .filter(Visit.case_id.in_(case_ids))
        .group_by(Visit.case_id)
        .all()
    )
    _record(
        db.query(ContactAttempt.case_id, func.max(ContactAttempt.sent_at))
        .filter(ContactAttempt.case_id.in_(case_ids))
        .group_by(ContactAttempt.case_id)
        .all()
    )
    _record(
        db.query(Promise.case_id, func.max(Promise.created_at))
        .filter(Promise.case_id.in_(case_ids))
        .group_by(Promise.case_id)
        .all()
    )
    _record(
        db.query(Promise.case_id, func.max(Promise.resolved_at))
        .filter(Promise.case_id.in_(case_ids))
        .group_by(Promise.case_id)
        .all()
    )
    _record(
        db.query(Dispute.case_id, func.max(Dispute.created_at))
        .filter(Dispute.case_id.in_(case_ids))
        .group_by(Dispute.case_id)
        .all()
    )
    _record(
        db.query(Dispute.case_id, func.max(Dispute.resolved_at))
        .filter(Dispute.case_id.in_(case_ids))
        .group_by(Dispute.case_id)
        .all()
    )
    _record(
        db.query(BorrowerNote.case_id, func.max(BorrowerNote.created_at))
        .filter(BorrowerNote.case_id.in_(case_ids))
        .group_by(BorrowerNote.case_id)
        .all()
    )
    return latest


def _apply_visibility_filter(query, db: Session, current_user: User):
    if current_user.role == UserRole.EXECUTIVE:
        return query
    if current_user.role == UserRole.AGENT:
        return query.filter(Case.assigned_agent_id == current_user.id)
    visible_ids = get_visible_user_ids(db, current_user)
    query = query.filter(
        or_(
            Case.assigned_agent_id.in_(visible_ids),
            Case.assigned_agent_id.is_(None),
        )
    )
    return apply_org_case_scope(query, current_user)


def can_view_case(db: Session, current_user: User, case: Case) -> bool:
    """Return True if current_user is authorized to view the given case."""
    if current_user.role == UserRole.EXECUTIVE:
        return True
    if current_user.role == UserRole.AGENT:
        return case.assigned_agent_id == current_user.id
    if not is_case_in_org_scope(current_user, case):
        return False
    if case.assigned_agent_id is None:
        return True
    return case.assigned_agent_id in get_visible_user_ids(db, current_user)


@router.post("/intake", response_model=IntakeSummaryResponse)
async def intake_cases_csv(
    file: UploadFile = File(...),
    auto_route: bool = Query(
        default=False,
        description="If true, run channel routing and allocation immediately after intake.",
    ),
    current_user: User = Depends(
        require_roles(UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
    ),
    db: Session = Depends(get_db),
) -> IntakeSummaryResponse:
    """Upload a CSV of overdue accounts, validate rows, deduplicate cases, and score them."""
    filename = (file.filename or "").lower()
    if not filename.endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are accepted for case intake.",
        )

    content = await file.read()
    try:
        summary = process_case_intake_csv(db, content=content, actor=current_user)
    except IntakeFileError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    allocation_summary = (
        run_routing_and_allocation(db, actor=current_user) if auto_route else None
    )
    response = IntakeSummaryResponse(**summary, allocation=allocation_summary)
    return IntakeSummaryResponse.model_validate(apply_masking(current_user.role, response))


@router.get("", response_model=CaseListResponse)
def list_cases(
    status_filter: CaseStatus | None = Query(default=None, alias="status"),
    channel: CaseChannel | None = Query(default=None),
    risk_band: Literal["HIGH", "MEDIUM", "LOW"] | None = Query(default=None),
    min_score: int | None = Query(default=None, ge=0, le=100),
    pin_code: str | None = Query(default=None, min_length=1, max_length=16),
    branch: str | None = Query(default=None, min_length=1, max_length=80),
    region: str | None = Query(default=None, min_length=1, max_length=80),
    portfolio_code: str | None = Query(default=None, min_length=1, max_length=64),
    is_default: bool | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    sort_by: Literal["risk_score", "dpd", "overdue_amount", "status", "updated_at"] = Query(
        default="risk_score"
    ),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseListResponse:
    """Return the role-scoped case queue with filters, search, sorting, and activity metadata."""
    query = (
        db.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .join(Borrower, LoanAccount.borrower_id == Borrower.id)
        .options(
            joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Case.assigned_agent),
        )
    )
    query = _apply_visibility_filter(query, db, current_user)

    now = utc_now()
    eff_score = effective_score_sql_expr(now=now)
    if status_filter is not None:
        query = query.filter(Case.status == status_filter)
    if channel is not None:
        query = query.filter(Case.channel == channel)
    if risk_band == "HIGH":
        query = query.filter(eff_score >= 60)
    elif risk_band == "MEDIUM":
        query = query.filter(eff_score >= 35, eff_score < 60)
    elif risk_band == "LOW":
        query = query.filter(eff_score < 35)
    if min_score is not None:
        query = query.filter(eff_score >= min_score)
    if pin_code is not None:
        query = query.filter(Borrower.pin_code == pin_code.strip())
    if branch is not None and branch.strip():
        query = query.filter(Case.branch == branch.strip())
    if region is not None and region.strip():
        query = query.filter(Case.region == region.strip())
    if portfolio_code is not None and portfolio_code.strip():
        query = query.filter(Case.portfolio_code == portfolio_code.strip())
    if is_default is not None:
        query = query.filter(Case.is_default == is_default)
    if q is not None and q.strip():
        term = q.strip()
        clauses = [Borrower.full_name.ilike(f"%{term}%")]
        ref_match = _CASE_REF_RE.match(term)
        if ref_match:
            digits = ref_match.group(1)
            clauses.append(Case.id == int(digits))
            if len(digits) >= 4:
                clauses.append(LoanAccount.account_number.ilike(f"%{digits[-4:]}"))
        masked_match = _MASKED_ACCOUNT_RE.match(term)
        if masked_match:
            clauses.append(LoanAccount.account_number.ilike(f"%{masked_match.group(1)}"))
        query = query.filter(or_(*clauses))

    total = query.count()
    is_asc = sort_dir == "asc"
    if sort_by == "risk_score":
        primary = (
            eff_score.asc().nulls_last()
            if is_asc
            else eff_score.desc().nulls_last()
        )
        order_cols = (primary, LoanAccount.dpd.desc(), LoanAccount.overdue_amount.desc(), Case.id.asc())
    elif sort_by == "dpd":
        primary = LoanAccount.dpd.asc() if is_asc else LoanAccount.dpd.desc()
        order_cols = (primary, eff_score.desc().nulls_last(), LoanAccount.overdue_amount.desc(), Case.id.asc())
    elif sort_by == "overdue_amount":
        primary = LoanAccount.overdue_amount.asc() if is_asc else LoanAccount.overdue_amount.desc()
        order_cols = (primary, eff_score.desc().nulls_last(), LoanAccount.dpd.desc(), Case.id.asc())
    elif sort_by == "status":
        primary = Case.status.asc() if is_asc else Case.status.desc()
        order_cols = (primary, eff_score.desc().nulls_last(), Case.id.asc())
    else:
        primary = Case.updated_at.asc() if is_asc else Case.updated_at.desc()
        order_cols = (primary, Case.id.asc())

    rows = (
        query.order_by(*order_cols)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    row_case_ids = [case.id for case in rows]
    last_activity_map = _get_last_activity_map(db, row_case_ids)
    override_map = get_active_override_map(db, row_case_ids, now=now)
    override_users = load_users_for_overrides(db, list(override_map.values()))
    items: list[CaseListItem] = []
    for case in rows:
        updated_utc = _as_utc(case.updated_at) or _as_utc(case.created_at)
        activity_ts = last_activity_map.get(case.id)
        if activity_ts is None or (updated_utc is not None and updated_utc > activity_ts):
            activity_ts = updated_utc
        agent = case.assigned_agent
        active_ov = override_map.get(case.id)
        effective_score = get_effective_score(case, active_ov)
        serialized_ov = serialize_override(active_ov, users_by_id=override_users, now=now)
        items.append(
            CaseListItem(
                id=case.id,
                case_reference=format_case_reference(case.id),
                masked_account=mask_account(case.account.account_number),
                status=case.status,
                channel=case.channel,
                risk_score=effective_score,
                original_risk_score=case.risk_score,
                score_band=get_score_band(effective_score) if effective_score is not None else None,
                active_override=ScoreOverrideItem(**serialized_ov) if serialized_ov else None,
                is_default=case.is_default,
                assigned_agent_id=case.assigned_agent_id,
                assigned_agent_name=agent.full_name if agent else None,
                assigned_agent_username=agent.username if agent else None,
                branch=case.branch,
                region=case.region,
                portfolio_code=case.portfolio_code,
                next_action=case.next_action,
                last_activity_at=activity_ts,
                borrower_name=case.account.borrower.full_name,
                phone=mask_phone(case.account.borrower.phone),
                city=case.account.borrower.city,
                pin_code=case.account.borrower.pin_code,
                overdue_amount=case.account.overdue_amount,
                dpd=case.account.dpd,
                missed_emis=case.account.missed_emis,
                created_at=case.created_at,
                updated_at=case.updated_at,
            )
        )
    response = CaseListResponse(items=items, total=total, page=page, page_size=page_size)
    return CaseListResponse.model_validate(apply_masking(current_user.role, response))


@router.get("/{case_id}", response_model=CaseDetailResponse)
def get_case_detail(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseDetailResponse:
    """Return full detail for one case including masked phone, reasons, and score history."""
    case = (
        db.query(Case)
        .options(
            joinedload(Case.account).joinedload(LoanAccount.borrower),
        )
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view this case.",
        )

    history_rows = (
        db.query(RiskScore)
        .filter(RiskScore.case_id == case.id)
        .order_by(RiskScore.id.desc())
        .all()
    )
    latest_reasons = list(history_rows[0].reasons) if history_rows else []
    borrower = case.account.borrower

    masked_email = mask_email(borrower.email)
    masked_address = mask_address(borrower.city, borrower.pin_code)
    account_summary = LoanAccountSummary(
        id=case.account.id,
        masked_account=mask_account(case.account.account_number),
        loan_amount=case.account.loan_amount,
        emi_amount=case.account.emi_amount,
        overdue_amount=case.account.overdue_amount,
        missed_emis=case.account.missed_emis,
        dpd=case.account.dpd,
        broken_promises=case.account.broken_promises,
        last_payment_date=case.account.last_payment_date,
    )
    payment_totals = get_case_payment_totals(db, case)
    contact_reveal_count = (
        db.query(AuditLog)
        .filter(
            AuditLog.action == "CONTACT_REVEALED",
            AuditLog.entity_type == "CASE",
            AuditLog.entity_id == str(case.id),
        )
        .count()
    )

    now = utc_now()
    expire_stale_score_overrides(db, now=now)
    active_ov = get_active_override_for_case(db, case.id, now=now)
    override_users = load_users_for_overrides(db, [active_ov] if active_ov else [])
    effective_score = get_effective_score(case, active_ov)
    serialized_ov = serialize_override(active_ov, users_by_id=override_users, now=now)

    response = CaseDetailResponse(
        id=case.id,
        status=case.status,
        channel=case.channel,
        risk_score=effective_score,
        original_risk_score=case.risk_score,
        score_band=get_score_band(effective_score) if effective_score is not None else None,
        active_override=ScoreOverrideItem(**serialized_ov) if serialized_ov else None,
        reasons=latest_reasons,
        is_default=case.is_default,
        assigned_agent_id=case.assigned_agent_id,
        branch=case.branch,
        region=case.region,
        portfolio_code=case.portfolio_code,
        next_action=case.next_action,
        next_action_note=case.next_action_note,
        borrower=BorrowerMasked(
            id=borrower.id,
            full_name=borrower.full_name,
            phone=mask_phone(borrower.phone),
            email=masked_email,
            address=masked_address,
            city=borrower.city,
            state=borrower.state,
            pin_code=borrower.pin_code,
            preferred_language=borrower.preferred_language,
            do_not_contact=bool(borrower.do_not_contact),
            do_not_contact_at=borrower.do_not_contact_at,
            do_not_contact_source=borrower.do_not_contact_source,
        ),
        account=account_summary,
        amount_paid=payment_totals["amount_paid"],
        amount_due=payment_totals["amount_due"],
        payment_summary=payment_totals["payment_summary"],
        contact_reveal_count=contact_reveal_count,
        score_history=[
            RiskScoreHistoryItem(
                id=entry.id,
                score=entry.score,
                band=get_score_band(entry.score),
                reasons=list(entry.reasons),
                model_version=entry.model_version,
                created_at=entry.created_at,
            )
            for entry in history_rows
        ],
        created_at=case.created_at,
        updated_at=case.updated_at,
    )
    return CaseDetailResponse.model_validate(apply_masking(current_user.role, response))


@router.post("/{case_id}/reveal-contact", response_model=RevealContactResponse)
def reveal_case_contact(
    case_id: int,
    payload: RevealContactRequest,
    response: Response,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> RevealContactResponse:
    """Temporarily reveal the borrower's full phone number to the assigned agent (audited, 20/hr cap)."""
    case = (
        db.query(Case)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if case.assigned_agent_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only reveal contact numbers for cases assigned to you.",
        )
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reveal contact number on a {case.status.value} case.",
        )

    cutoff = utc_now() - timedelta(hours=1)
    recent_reveals = (
        db.query(AuditLog)
        .filter(
            AuditLog.actor_id == current_user.id,
            AuditLog.action == "CONTACT_REVEALED",
            AuditLog.created_at >= cutoff,
        )
        .count()
    )
    if recent_reveals >= 20:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Hourly contact reveal limit (20 per hour) reached. Try again later.",
        )

    log_action(
        db,
        action="CONTACT_REVEALED",
        entity_type="CASE",
        entity_id=str(case.id),
        actor_id=current_user.id,
        actor_role=current_user.role.value,
        details={
            "agent_id": current_user.id,
            "case_id": case.id,
            "reason": payload.reason,
        },
    )
    db.commit()

    response.headers["Cache-Control"] = "no-store"
    return RevealContactResponse(
        case_id=case.id,
        phone=case.account.borrower.phone,
        reason=payload.reason,
        expires_in_seconds=30,
    )


_PHONE_SCRUB_RE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")
_EMAIL_SCRUB_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _scrub_reason_text(text: str) -> str:
    cleaned = _PHONE_SCRUB_RE.sub("[REDACTED]", text.strip())
    return _EMAIL_SCRUB_RE.sub("[REDACTED]", cleaned)


@router.post("/{case_id}/contact-preference", response_model=ContactPreferenceResponse)
def update_contact_preference(
    case_id: int,
    payload: ContactPreferenceRequest,
    current_user: User = Depends(
        require_roles(UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
    ),
    db: Session = Depends(get_db),
) -> ContactPreferenceResponse:
    """Allow managers to set or clear borrower digital-reminder opt-out with an audited reason."""
    enforce_rate_limit(key=f"contact-pref:{current_user.id}", limit=30, window_seconds=60)
    case = (
        db.query(Case)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to update contact preferences for this case.",
        )

    cleaned_reason = payload.reason.strip()
    if len(cleaned_reason) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reason must be at least 3 characters.",
        )

    borrower = case.account.borrower
    previous_flag = bool(borrower.do_not_contact)
    previous_source = borrower.do_not_contact_source

    if payload.do_not_contact:
        borrower.do_not_contact = True
        borrower.do_not_contact_at = utc_now()
        borrower.do_not_contact_source = "MANAGER"
    else:
        borrower.do_not_contact = False
        borrower.do_not_contact_at = None
        borrower.do_not_contact_source = None

    log_action(
        db,
        action="CONTACT_PREFERENCE_CHANGED",
        entity_type="BORROWER",
        entity_id=str(borrower.id),
        actor_id=current_user.id,
        actor_role=current_user.role.value,
        details={
            "borrower_id": borrower.id,
            "case_id": case.id,
            "previous_do_not_contact": previous_flag,
            "previous_source": previous_source,
            "do_not_contact": bool(borrower.do_not_contact),
            "source": borrower.do_not_contact_source,
            "reason": _scrub_reason_text(cleaned_reason),
        },
    )
    db.commit()
    db.refresh(borrower)

    return ContactPreferenceResponse(
        case_id=case.id,
        borrower_id=borrower.id,
        do_not_contact=bool(borrower.do_not_contact),
        do_not_contact_at=borrower.do_not_contact_at,
        do_not_contact_source=borrower.do_not_contact_source,
    )


@router.post("/{case_id}/score-override", response_model=ScoreOverrideItem)
def set_case_score_override(
    case_id: int,
    payload: ScoreOverrideRequest,
    current_user: User = Depends(
        require_roles(UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
    ),
    db: Session = Depends(get_db),
) -> ScoreOverrideItem:
    """Apply a temporary manager score override without altering computed score history."""
    enforce_rate_limit(key=f"override:write:{current_user.id}", limit=30, window_seconds=60)
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to override scores for this case.",
        )
    try:
        saved = create_score_override(
            db,
            case=case,
            manager=current_user,
            new_band=payload.new_band,
            new_score=payload.new_score,
            reason=payload.reason,
            expires_in_days=payload.expires_in_days,
        )
    except OverrideError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ScoreOverrideItem(**saved)


@router.post("/{case_id}/score-override/revoke", response_model=ScoreOverrideItem)
def revoke_case_score_override(
    case_id: int,
    current_user: User = Depends(
        require_roles(UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
    ),
    db: Session = Depends(get_db),
) -> ScoreOverrideItem:
    """Revoke the active manager score override on a case."""
    enforce_rate_limit(key=f"override:write:{current_user.id}", limit=30, window_seconds=60)
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to revoke score overrides for this case.",
        )
    try:
        revoked = revoke_score_override(db, case=case, manager=current_user)
    except OverrideError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ScoreOverrideItem(**revoked)
