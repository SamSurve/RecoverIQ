"""Module 7 routes for raising, listing, and resolving borrower disputes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.cases import Case
from app.models.enums import DisputeStatus, UserRole
from app.models.users import User
from app.routers.cases import can_view_case
from app.schemas.disputes import (
    CaseDisputesResponse,
    DisputeCreateRequest,
    DisputeItem,
    DisputeListResponse,
    DisputeResolveRequest,
)
from app.services.disputes import (
    DisputeError,
    list_case_disputes,
    list_disputes,
    raise_dispute,
    resolve_dispute,
)
from app.utils.masking import apply_masking

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.post("/cases/{case_id}/disputes", response_model=DisputeItem, tags=["disputes"])
def create_case_dispute(
    case_id: int,
    payload: DisputeCreateRequest,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> DisputeItem:
    """Raise an OPEN dispute on an agent's own assigned case (sets case to DISPUTED)."""
    try:
        result = raise_dispute(
            db,
            case_id=case_id,
            agent=current_user,
            reason_code=payload.reason_code,
            description=payload.description,
        )
    except DisputeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return DisputeItem.model_validate(apply_masking(current_user.role, result))


@router.get("/cases/{case_id}/disputes", response_model=CaseDisputesResponse, tags=["disputes"])
def read_case_disputes(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseDisputesResponse:
    """Return dispute history for one visible case, newest first."""
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view disputes for this case.",
        )

    items = list_case_disputes(db, case_id=case_id)
    return CaseDisputesResponse.model_validate(
        apply_masking(
            current_user.role,
            {"case_id": case_id, "items": items},
        )
    )


@router.get("/disputes", response_model=DisputeListResponse, tags=["disputes"])
def read_disputes(
    status_filter: DisputeStatus | None = Query(default=None, alias="status"),
    case_id: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DisputeListResponse:
    """Return paginated, role-scoped disputes."""
    result = list_disputes(
        db,
        current_user=current_user,
        status_filter=status_filter,
        case_id=case_id,
        page=page,
        page_size=page_size,
    )
    return DisputeListResponse.model_validate(apply_masking(current_user.role, result))


@router.post("/disputes/{dispute_id}/resolve", response_model=DisputeItem, tags=["disputes"])
def resolve_case_dispute(
    dispute_id: int,
    payload: DisputeResolveRequest,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> DisputeItem:
    """Resolve a dispute as owner or higher manager (never marks a case PAID or CLOSED)."""
    try:
        result = resolve_dispute(
            db,
            dispute_id=dispute_id,
            manager=current_user,
            outcome=payload.outcome,
            note=payload.note,
        )
    except DisputeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return DisputeItem.model_validate(apply_masking(current_user.role, result))
