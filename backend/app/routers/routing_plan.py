"""Module R routes for suggested agent daily visit routes (straight-line haversine distance)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.enums import UserRole
from app.models.users import User
from app.schemas.routing_plan import RoutePlanResponse
from app.services.routing_plan import (
    RoutePlanError,
    build_agent_route_plan,
    get_manager_agent_route_plan,
)
from app.utils.masking import apply_masking

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.get("/agent/route-plan", response_model=RoutePlanResponse, tags=["route-plan"])
def read_own_route_plan(
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> RoutePlanResponse:
    """Return suggested visit order for the signed-in agent's own open FIELD cases."""
    plan = build_agent_route_plan(db, agent=current_user)
    return RoutePlanResponse.model_validate(apply_masking(current_user.role, plan))


@router.get(
    "/manager/agents/{agent_id}/route-plan",
    response_model=RoutePlanResponse,
    tags=["route-plan"],
)
def read_manager_agent_route_plan(
    agent_id: int,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> RoutePlanResponse:
    """Return one visible agent's suggested route plan (404 outside scope; audited IDs only)."""
    try:
        plan = get_manager_agent_route_plan(db, manager=current_user, agent_id=agent_id)
    except RoutePlanError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return RoutePlanResponse.model_validate(apply_masking(current_user.role, plan))
