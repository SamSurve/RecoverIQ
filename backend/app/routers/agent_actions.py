"""Module 5 agent action routes: visits, calls, case timeline, and agent summary."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.cases import Case
from app.models.enums import UserRole
from app.models.users import User
from app.routers.cases import can_view_case
from app.schemas.agent_actions import (
    AgentSummaryResponse,
    CallCreateRequest,
    CallResponse,
    CaseTimelineResponse,
    TimelineEvent,
    VisitCreateRequest,
    VisitResponse,
)
from app.services.agent_actions import (
    AgentActionError,
    get_agent_summary,
    get_case_timeline,
    record_call,
    record_visit,
)

router = APIRouter()


@router.post("/cases/{case_id}/visits", response_model=VisitResponse, tags=["cases"])
def create_visit(
    case_id: int,
    payload: VisitCreateRequest,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> VisitResponse:
    """Record a GPS check-in visit for a case assigned to the logged-in agent."""
    try:
        result = record_visit(
            db,
            case_id=case_id,
            agent=current_user,
            latitude=payload.latitude,
            longitude=payload.longitude,
            outcome=payload.outcome,
            notes=payload.notes,
            client_action_id=payload.client_action_id,
            captured_at=payload.captured_at,
        )
    except AgentActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return VisitResponse(**result)


@router.post("/cases/{case_id}/calls", response_model=CallResponse, tags=["cases"])
def create_call(
    case_id: int,
    payload: CallCreateRequest,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> CallResponse:
    """Log an outbound borrower call for a case assigned to the logged-in agent."""
    try:
        result = record_call(
            db,
            case_id=case_id,
            agent=current_user,
            outcome=payload.outcome,
            notes=payload.notes,
            client_action_id=payload.client_action_id,
            captured_at=payload.captured_at,
        )
    except AgentActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return CallResponse(**result)


@router.get("/cases/{case_id}/timeline", response_model=CaseTimelineResponse, tags=["cases"])
def read_case_timeline(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseTimelineResponse:
    """Return merged, chronological activity events for a visible case."""
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view this case timeline.",
        )

    items = get_case_timeline(db, case_id=case_id)
    return CaseTimelineResponse(
        case_id=case_id,
        items=[TimelineEvent(**item) for item in items],
    )


@router.get("/agent/summary", response_model=AgentSummaryResponse, tags=["agent"])
def read_agent_summary(
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> AgentSummaryResponse:
    """Return open case count, high-risk count, visits today, and calls today."""
    return AgentSummaryResponse(**get_agent_summary(db, agent=current_user))
