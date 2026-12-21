"""Module 8B dashboard metrics routes (manager-only) and self-only agent progress route."""

from __future__ import annotations

from datetime import date

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.enums import UserRole
from app.models.users import User
from app.schemas.dashboard import (
    AgentProgressResponse,
    DashboardActivityResponse,
    DashboardAgeingResponse,
    DashboardAgentsResponse,
    DashboardMapCasesResponse,
    DashboardPortfolioResponse,
    DashboardSentimentResponse,
    DashboardSummaryResponse,
    CostPerRecoveryResponse,
)
from app.services.metrics import (
    get_agent_progress,
    get_agents_leaderboard,
    get_cost_per_recovery,
    get_dashboard_activity,
    get_dashboard_ageing,
    get_dashboard_summary,
    get_map_cases,
    get_portfolio_breakdown,
)
from app.services.sentiment_view import get_sentiment_dashboard

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
PORTFOLIO_ROLES = (UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.get("/dashboard/summary", response_model=DashboardSummaryResponse, tags=["dashboard"])
def read_dashboard_summary(
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    branch: str | None = Query(default=None, min_length=1, max_length=80),
    region: str | None = Query(default=None, min_length=1, max_length=80),
    portfolio_code: str | None = Query(default=None, min_length=1, max_length=64),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return real KPIs and status/channel/promise/dispute counts for caller scope."""
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The 'from' date cannot be after the 'to' date.",
        )
    return DashboardSummaryResponse(
        **get_dashboard_summary(
            db,
            caller=current_user,
            from_date=from_date,
            to_date=to_date,
            branch=branch,
            region=region,
            portfolio_code=portfolio_code,
        )
    )


@router.get("/dashboard/ageing", response_model=DashboardAgeingResponse, tags=["dashboard"])
def read_dashboard_ageing(
    branch: str | None = Query(default=None, min_length=1, max_length=80),
    region: str | None = Query(default=None, min_length=1, max_length=80),
    portfolio_code: str | None = Query(default=None, min_length=1, max_length=64),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardAgeingResponse:
    """Return case count and overdue amount per configured DPD bucket."""
    return DashboardAgeingResponse(
        **get_dashboard_ageing(
            db,
            caller=current_user,
            branch=branch,
            region=region,
            portfolio_code=portfolio_code,
        )
    )


@router.get(
    "/dashboard/cost-per-recovery",
    response_model=CostPerRecoveryResponse,
    tags=["dashboard"],
)
def read_cost_per_recovery(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> CostPerRecoveryResponse:
    """Return transparent cost-per-recovery calculation (null when nothing is collected)."""
    return CostPerRecoveryResponse(**get_cost_per_recovery(db, caller=current_user))


@router.get("/dashboard/agents", response_model=DashboardAgentsResponse, tags=["dashboard"])
def read_dashboard_agents(
    sort_by: str = Query(default="confirmed_collected"),
    sort_dir: str = Query(default="desc"),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardAgentsResponse:
    """Return the REAL agent leaderboard scoped to caller's visible team."""
    return DashboardAgentsResponse(
        **get_agents_leaderboard(db, caller=current_user, sort_by=sort_by, sort_dir=sort_dir)
    )


@router.get("/dashboard/activity", response_model=DashboardActivityResponse, tags=["dashboard"])
def read_dashboard_activity(
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardActivityResponse:
    """Return recent masked activity events in caller scope (first name + case ref only)."""
    return DashboardActivityResponse(
        **get_dashboard_activity(db, caller=current_user, limit=limit)
    )


@router.get("/dashboard/map-cases", response_model=DashboardMapCasesResponse, tags=["dashboard"])
def read_dashboard_map_cases(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardMapCasesResponse:
    """Return scoped cases with illustrative pin-code centre coordinates."""
    return DashboardMapCasesResponse(**get_map_cases(db, caller=current_user))


@router.get("/dashboard/portfolio", response_model=DashboardPortfolioResponse, tags=["dashboard"])
def read_dashboard_portfolio(
    current_user: User = Depends(require_roles(*PORTFOLIO_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardPortfolioResponse:
    """Return portfolio totals by city and L2 team (L1_MANAGER and EXECUTIVE only)."""
    return DashboardPortfolioResponse(**get_portfolio_breakdown(db, caller=current_user))


@router.get("/dashboard/sentiment", response_model=DashboardSentimentResponse, tags=["dashboard"])
def read_dashboard_sentiment(
    level: Literal["state", "city", "case"] = Query(default="state"),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardSentimentResponse:
    """Return scoped rule-based sentiment by state, city, or case with privacy minimum floor."""
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The 'from' date cannot be after the 'to' date.",
        )
    return DashboardSentimentResponse(
        **get_sentiment_dashboard(
            db,
            caller=current_user,
            level=level,
            from_date=from_date,
            to_date=to_date,
        )
    )


@router.get("/agent/progress", response_model=AgentProgressResponse, tags=["agent"])
def read_agent_progress(
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> AgentProgressResponse:
    """Return self-only activity counts and leaderboard rank (rank/total only)."""
    return AgentProgressResponse(**get_agent_progress(db, agent=current_user))
