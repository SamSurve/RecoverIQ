"""Module 6 routes for digital nudges and contact-attempt history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.cases import Case
from app.models.enums import UserRole
from app.models.users import LoanAccount, User
from app.routers.cases import can_view_case
from app.schemas.nudges import (
    ContactAttemptItem,
    ContactAttemptListResponse,
    NudgeResultResponse,
    NudgeRunResponse,
    NudgeSendRequest,
)
from app.services.nudges import (
    NudgeError,
    list_contact_attempts,
    run_digital_nudges,
    send_nudge_for_case,
)

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.post("/cases/{case_id}/nudges", response_model=NudgeResultResponse, tags=["nudges"])
def send_case_nudge(
    case_id: int,
    payload: NudgeSendRequest | None = None,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NudgeResultResponse:
    """Evaluate quiet hours and frequency caps, then send (MOCK) or block a digital nudge."""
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
            detail="You are not authorized to nudge this case.",
        )

    req = payload or NudgeSendRequest()
    try:
        result = send_nudge_for_case(
            db,
            case=case,
            actor=current_user,
            settings=settings,
            channel=req.channel,
            at=req.at,
        )
    except NudgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return NudgeResultResponse(**result)


@router.post("/nudges/run", response_model=NudgeRunResponse, tags=["nudges"])
def run_nudges_batch(
    payload: NudgeSendRequest | None = None,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NudgeRunResponse:
    """Run mock nudges for every visible DIGITAL case that is currently due."""
    req = payload or NudgeSendRequest()
    try:
        summary = run_digital_nudges(
            db,
            actor=current_user,
            settings=settings,
            channel=req.channel,
            at=req.at,
        )
    except NudgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return NudgeRunResponse(**summary)


@router.get(
    "/cases/{case_id}/contact-attempts",
    response_model=ContactAttemptListResponse,
    tags=["cases"],
)
def read_case_contact_attempts(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ContactAttemptListResponse:
    """List outbound contact attempts and compliance blocks for a visible case."""
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view contact attempts for this case.",
        )

    items = list_contact_attempts(db, case_id=case_id, viewer_role=current_user.role)
    return ContactAttemptListResponse(
        case_id=case_id,
        items=[ContactAttemptItem(**item) for item in items],
    )
