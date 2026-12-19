"""Case intake, ranked queue, and case detail routes (Module 3)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, get_visible_user_ids, require_roles
from app.models.cases import Case, RiskScore
from app.models.enums import CaseStatus, UserRole
from app.models.users import Borrower, LoanAccount, User
from app.schemas.cases import (
    BorrowerMasked,
    CaseDetailResponse,
    CaseListItem,
    CaseListResponse,
    IntakeSummaryResponse,
    LoanAccountSummary,
    RiskScoreHistoryItem,
)
from app.services.allocation import run_routing_and_allocation
from app.services.intake import IntakeFileError, process_case_intake_csv
from app.services.payments import get_case_payment_totals
from app.services.scoring import get_score_band
from app.utils.masking import mask_address, mask_email, mask_phone

router = APIRouter(prefix="/cases", tags=["cases"])


def _apply_visibility_filter(query, db: Session, current_user: User):
    if current_user.role == UserRole.EXECUTIVE:
        return query
    if current_user.role == UserRole.AGENT:
        return query.filter(Case.assigned_agent_id == current_user.id)
    visible_ids = get_visible_user_ids(db, current_user)
    return query.filter(
        or_(
            Case.assigned_agent_id.in_(visible_ids),
            Case.assigned_agent_id.is_(None),
        )
    )


def can_view_case(db: Session, current_user: User, case: Case) -> bool:
    """Return True if current_user is authorized to view the given case."""
    if current_user.role == UserRole.EXECUTIVE:
        return True
    if current_user.role == UserRole.AGENT:
        return case.assigned_agent_id == current_user.id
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
    return IntakeSummaryResponse(**summary, allocation=allocation_summary)


@router.get("", response_model=CaseListResponse)
def list_cases(
    status_filter: CaseStatus | None = Query(default=None, alias="status"),
    min_score: int | None = Query(default=None, ge=0, le=100),
    pin_code: str | None = Query(default=None, min_length=1, max_length=16),
    is_default: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseListResponse:
    """Return the role-scoped case queue sorted by risk_score, dpd, overdue_amount, and id."""
    query = (
        db.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .join(Borrower, LoanAccount.borrower_id == Borrower.id)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
    )
    query = _apply_visibility_filter(query, db, current_user)

    if status_filter is not None:
        query = query.filter(Case.status == status_filter)
    if min_score is not None:
        query = query.filter(Case.risk_score >= min_score)
    if pin_code is not None:
        query = query.filter(Borrower.pin_code == pin_code.strip())
    if is_default is not None:
        query = query.filter(Case.is_default == is_default)

    total = query.count()
    rows = (
        query.order_by(
            Case.risk_score.desc().nulls_last(),
            LoanAccount.dpd.desc(),
            LoanAccount.overdue_amount.desc(),
            Case.id.asc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [
        CaseListItem(
            id=case.id,
            status=case.status,
            channel=case.channel,
            risk_score=case.risk_score,
            score_band=get_score_band(case.risk_score) if case.risk_score is not None else None,
            is_default=case.is_default,
            assigned_agent_id=case.assigned_agent_id,
            next_action=case.next_action,
            borrower_name=case.account.borrower.full_name,
            phone=mask_phone(case.account.borrower.phone),
            city=case.account.borrower.city,
            pin_code=case.account.borrower.pin_code,
            account_number=case.account.account_number,
            overdue_amount=case.account.overdue_amount,
            dpd=case.account.dpd,
            missed_emis=case.account.missed_emis,
            created_at=case.created_at,
            updated_at=case.updated_at,
        )
        for case in rows
    ]
    return CaseListResponse(items=items, total=total, page=page, page_size=page_size)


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

    is_agent = current_user.role == UserRole.AGENT
    masked_email = mask_email(borrower.email) if is_agent else borrower.email
    masked_address = mask_address(borrower.city, borrower.pin_code) if is_agent else borrower.address
    payment_totals = get_case_payment_totals(db, case)

    return CaseDetailResponse(
        id=case.id,
        status=case.status,
        channel=case.channel,
        risk_score=case.risk_score,
        score_band=get_score_band(case.risk_score) if case.risk_score is not None else None,
        reasons=latest_reasons,
        is_default=case.is_default,
        assigned_agent_id=case.assigned_agent_id,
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
        ),
        account=LoanAccountSummary.model_validate(case.account),
        amount_paid=payment_totals["amount_paid"],
        amount_due=payment_totals["amount_due"],
        payment_summary=payment_totals["payment_summary"],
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
