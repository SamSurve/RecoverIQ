"""Allocation, reassignment, workload, unassigned, and routing config routes (Module 4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.cases import Case
from app.models.enums import UserRole
from app.models.users import User
from app.routers.cases import can_view_case
from app.schemas.allocation import (
    AgentDirectoryItem,
    AgentDirectoryResponse,
    AllocationHistoryItem,
    AllocationRunResponse,
    CaseAllocationsResponse,
    ReassignRequest,
    ReassignResponse,
    RoutingConfigResponse,
    RoutingConfigUpdateRequest,
    UnassignedCaseItem,
    UnassignedCasesResponse,
    WorkloadResponse,
)
from app.services.allocation import (
    AllocationError,
    get_case_allocations,
    get_routing_config,
    get_unassigned_field_cases,
    get_workload_summary,
    list_team_agents,
    reassign_case,
    run_routing_and_allocation,
    update_routing_config,
)

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
CONFIG_ROLES = (UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.get("/agents", response_model=AgentDirectoryResponse, tags=["agents"])
def read_team_agents(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> AgentDirectoryResponse:
    """List agents in the caller's visible team for reassign dropdowns (no contact details)."""
    items = list_team_agents(db, actor=current_user)
    return AgentDirectoryResponse(
        items=[AgentDirectoryItem(**item) for item in items],
        total=len(items),
    )


@router.post("/allocation/run", response_model=AllocationRunResponse, tags=["allocation"])
def run_allocation(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> AllocationRunResponse:
    """Route all NEW unrouted cases and allocate FIELD cases to visible agents."""
    result = run_routing_and_allocation(db, actor=current_user)
    return AllocationRunResponse(**result)


@router.post("/cases/{case_id}/reassign", response_model=ReassignResponse, tags=["cases"])
def reassign_case_endpoint(
    case_id: int,
    payload: ReassignRequest,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> ReassignResponse:
    """Reassign a case to an active, visible, under-capacity agent while keeping history."""
    try:
        result = reassign_case(
            db,
            case_id=case_id,
            target_agent_id=payload.agent_id,
            reason=payload.reason,
            actor=current_user,
        )
    except AllocationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ReassignResponse(**result)


@router.get("/allocation/workload", response_model=WorkloadResponse, tags=["allocation"])
def read_agent_workload(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> WorkloadResponse:
    """Return open workload, capacity, pin codes, and DPD bucket counts per visible agent."""
    result = get_workload_summary(db, actor=current_user)
    return WorkloadResponse(**result)


@router.get("/allocation/unassigned", response_model=UnassignedCasesResponse, tags=["allocation"])
def read_unassigned_cases(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> UnassignedCasesResponse:
    """Return FIELD cases that currently have no agent assigned, with live reason codes."""
    items = get_unassigned_field_cases(db, actor=current_user)
    return UnassignedCasesResponse(
        items=[UnassignedCaseItem(**item) for item in items],
        total=len(items),
    )


@router.get("/cases/{case_id}/allocations", response_model=CaseAllocationsResponse, tags=["cases"])
def read_case_allocations(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseAllocationsResponse:
    """Return the immutable allocation history trail for one case."""
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view allocations for this case.",
        )

    rows = get_case_allocations(db, case_id=case_id)
    return CaseAllocationsResponse(
        case_id=case_id,
        items=[AllocationHistoryItem(**row) for row in rows],
    )


@router.get("/config/routing", response_model=RoutingConfigResponse, tags=["config"])
def read_routing_config(
    _current_user: User = Depends(require_roles(*CONFIG_ROLES)),
    db: Session = Depends(get_db),
) -> RoutingConfigResponse:
    """Read active routing threshold, agent capacity limit, and DPD bucket labels."""
    return RoutingConfigResponse(**get_routing_config(db))


@router.put("/config/routing", response_model=RoutingConfigResponse, tags=["config"])
def update_routing_config_endpoint(
    payload: RoutingConfigUpdateRequest,
    current_user: User = Depends(require_roles(*CONFIG_ROLES)),
    db: Session = Depends(get_db),
) -> RoutingConfigResponse:
    """Update field_score_threshold and/or max_cases_per_agent (audited)."""
    try:
        updated = update_routing_config(
            db,
            field_score_threshold=payload.field_score_threshold,
            max_cases_per_agent=payload.max_cases_per_agent,
            actor=current_user,
        )
    except AllocationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return RoutingConfigResponse(**updated)
