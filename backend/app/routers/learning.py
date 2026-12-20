"""Module 9B routes for outcome analytics, rule-weight tuning suggestions, rescoring, and next actions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import get_current_user, require_roles
from app.models.cases import Case
from app.models.enums import SuggestionStatus, UserRole
from app.models.users import LoanAccount, User
from app.routers.cases import can_view_case
from app.schemas.learning import (
    LearningOutcomesResponse,
    LearningRunResponse,
    NextActionsResponse,
    RescoreResponse,
    ScoringSuggestionListResponse,
    SuggestionDecisionRequest,
    SuggestionDecisionResponse,
)
from app.services.learning import (
    LearningError,
    compute_outcome_analytics,
    decide_suggestion,
    get_case_next_actions,
    list_scoring_suggestions,
    rescore_open_cases,
    run_learning_suggestions,
)
from app.services.scoring import get_active_model_version, get_active_weight_map

router = APIRouter()

MANAGER_READ_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
GOVERNANCE_WRITE_ROLES = (UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.get("/learning/outcomes", response_model=LearningOutcomesResponse, tags=["learning"])
def read_learning_outcomes(
    _current_user: User = Depends(require_roles(*MANAGER_READ_ROLES)),
    db: Session = Depends(get_db),
) -> LearningOutcomesResponse:
    """Return real confirmed outcome counts and rates by score band and scoring factor."""
    return LearningOutcomesResponse(**compute_outcome_analytics(db))


@router.post("/learning/run", response_model=LearningRunResponse, tags=["learning"])
def trigger_learning_run(
    _request: Request,
    current_user: User = Depends(require_roles(*GOVERNANCE_WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> LearningRunResponse:
    """Recompute rule-weight tuning suggestions from past outcomes (never auto-applies)."""
    enforce_rate_limit(key=f"learning:write:{current_user.id}", limit=30, window_seconds=60)
    try:
        summary = run_learning_suggestions(db, actor=current_user)
    except LearningError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return LearningRunResponse(**summary)


@router.get(
    "/learning/suggestions",
    response_model=ScoringSuggestionListResponse,
    tags=["learning"],
)
def read_learning_suggestions(
    status_filter: SuggestionStatus | None = Query(default=None, alias="status"),
    _current_user: User = Depends(require_roles(*MANAGER_READ_ROLES)),
    db: Session = Depends(get_db),
) -> ScoringSuggestionListResponse:
    """List pending and decided rule-weight tuning suggestions (L2 read-only, L1/EXEC review)."""
    items = list_scoring_suggestions(db, status_filter=status_filter)
    return ScoringSuggestionListResponse(
        model_version=get_active_model_version(db),
        active_weights=get_active_weight_map(db),
        items=items,
        total=len(items),
    )


@router.post(
    "/learning/suggestions/{suggestion_id}/decide",
    response_model=SuggestionDecisionResponse,
    tags=["learning"],
)
def decide_learning_suggestion(
    suggestion_id: int,
    payload: SuggestionDecisionRequest,
    current_user: User = Depends(require_roles(*GOVERNANCE_WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> SuggestionDecisionResponse:
    """Approve or reject a PENDING weight-tuning suggestion (L1_MANAGER / EXECUTIVE only)."""
    enforce_rate_limit(key=f"learning:write:{current_user.id}", limit=30, window_seconds=60)
    try:
        result = decide_suggestion(
            db,
            suggestion_id=suggestion_id,
            decision=payload.decision,
            note=payload.note,
            actor=current_user,
        )
    except LearningError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return SuggestionDecisionResponse(**result)


@router.post("/learning/rescore", response_model=RescoreResponse, tags=["learning"])
def trigger_rescore_open_cases(
    current_user: User = Depends(require_roles(*GOVERNANCE_WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> RescoreResponse:
    """Rescore open cases only using approved weights, keeping full risk_scores history."""
    enforce_rate_limit(key=f"learning:write:{current_user.id}", limit=30, window_seconds=60)
    try:
        summary = rescore_open_cases(db, actor=current_user)
    except LearningError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return RescoreResponse(**summary)


@router.get("/cases/{case_id}/next-actions", response_model=NextActionsResponse, tags=["learning"])
def read_case_next_actions(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NextActionsResponse:
    """Return read-only rule-based next-best-action hints with plain-language reasons."""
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
            detail="You are not authorized to view next-action suggestions for this case.",
        )
    return NextActionsResponse(**get_case_next_actions(db, case=case))
