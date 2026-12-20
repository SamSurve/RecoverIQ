"""Module 7 routes for promises-to-pay, broken-promise checks, and escalations."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import get_current_user, get_visible_user_ids, require_roles
from app.models.cases import Case
from app.models.enums import PromiseStatus, UserRole
from app.models.users import User
from app.routers.cases import can_view_case
from app.schemas.promises import (
    CasePromisesResponse,
    EscalationAcknowledgeRequest,
    EscalationAcknowledgeResponse,
    EscalationListResponse,
    PromiseCancelRequest,
    PromiseCheckRequest,
    PromiseCheckResponse,
    PromiseCreateRequest,
    PromiseItem,
    PromiseListResponse,
)
from app.services.promises import (
    PromiseError,
    acknowledge_escalation,
    cancel_promise,
    check_promises,
    create_promise,
    get_promise_timezone,
    list_case_promises,
    list_escalations,
    list_promises,
    resolve_check_time,
)
from app.utils.masking import apply_masking

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.post("/cases/{case_id}/promises", response_model=PromiseItem, tags=["promises"])
def create_case_promise(
    case_id: int,
    payload: PromiseCreateRequest,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> PromiseItem:
    """Record a single OPEN promise-to-pay on an agent's own assigned case."""
    try:
        result = create_promise(
            db,
            case_id=case_id,
            agent=current_user,
            promised_date=payload.promised_date,
            promised_amount=payload.promised_amount,
            note=payload.note,
            client_action_id=payload.client_action_id,
            captured_at=payload.captured_at,
        )
    except PromiseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PromiseItem.model_validate(apply_masking(current_user.role, result))


@router.get("/cases/{case_id}/promises", response_model=CasePromisesResponse, tags=["promises"])
def read_case_promises(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CasePromisesResponse:
    """Return promise history for one visible case, newest first."""
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view promises for this case.",
        )

    items = list_case_promises(db, case_id=case_id)
    return CasePromisesResponse.model_validate(
        apply_masking(current_user.role, {"case_id": case_id, "items": items})
    )


@router.get("/promises", response_model=PromiseListResponse, tags=["promises"])
def read_promises(
    status_filter: PromiseStatus | None = Query(default=None, alias="status"),
    due_before: date | None = Query(default=None),
    case_id: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PromiseListResponse:
    """Return paginated, role-scoped promises with optional status, due_before, and case filters."""
    result = list_promises(
        db,
        current_user=current_user,
        status_filter=status_filter,
        due_before=due_before,
        case_id=case_id,
        page=page,
        page_size=page_size,
    )
    return PromiseListResponse.model_validate(apply_masking(current_user.role, result))


@router.post("/promises/{promise_id}/cancel", response_model=PromiseItem, tags=["promises"])
def cancel_existing_promise(
    promise_id: int,
    payload: PromiseCancelRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PromiseItem:
    """Cancel an OPEN promise with a reason (audited) so a replacement promise can be recorded."""
    try:
        result = cancel_promise(
            db,
            promise_id=promise_id,
            actor=current_user,
            reason=payload.reason,
        )
    except PromiseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PromiseItem.model_validate(apply_masking(current_user.role, result))


@router.post("/promises/check", response_model=PromiseCheckResponse, tags=["promises"])
def run_promise_check(
    payload: PromiseCheckRequest | None = None,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PromiseCheckResponse:
    """Evaluate all OPEN promises in caller scope (`at` override disabled in production)."""
    req = payload or PromiseCheckRequest()
    tz = get_promise_timezone(db)
    try:
        eval_utc = resolve_check_time(at=req.at, settings=settings, tz=tz)
    except PromiseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    scope_ids = (
        None
        if current_user.role == UserRole.EXECUTIVE
        else get_visible_user_ids(db, current_user)
    )
    result = check_promises(db, now=eval_utc, scope_user_ids=scope_ids, actor=current_user)
    return PromiseCheckResponse(**result)


@router.get("/escalations", response_model=EscalationListResponse, tags=["escalations"])
def read_escalations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> EscalationListResponse:
    """List broken-promise cases escalated to the caller or their team, newest first."""
    result = list_escalations(db, current_user=current_user, page=page, page_size=page_size)
    return EscalationListResponse.model_validate(apply_masking(current_user.role, result))


@router.post(
    "/escalations/{case_id}/acknowledge",
    response_model=EscalationAcknowledgeResponse,
    tags=["escalations"],
)
def acknowledge_case_escalation(
    case_id: int,
    payload: EscalationAcknowledgeRequest,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> EscalationAcknowledgeResponse:
    """Record a manager next action on a broken-promise escalated case without changing payment status."""
    try:
        result = acknowledge_escalation(
            db,
            case_id=case_id,
            manager=current_user,
            next_action=payload.next_action,
            note=payload.note,
        )
    except PromiseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return EscalationAcknowledgeResponse(**result)
