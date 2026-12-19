"""Module 8B routes for agent shift-gated live location tracking and manager trails."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.enums import UserRole
from app.models.users import User
from app.schemas.location import (
    ActiveShiftResponse,
    AgentTrailResponse,
    LiveLocationsResponse,
    LocationPingRequest,
    LocationPingResponse,
    ShiftResponse,
)
from app.services.location import (
    LocationError,
    end_shift,
    get_active_shift,
    get_agent_trail,
    list_live_locations,
    record_location_ping,
    start_shift,
)

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.get("/agent/shift/active", response_model=ActiveShiftResponse, tags=["location"])
def read_active_shift(
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> ActiveShiftResponse:
    """Return whether the authenticated agent currently has an active shift."""
    shift = get_active_shift(db, agent_id=current_user.id)
    if shift is None:
        return ActiveShiftResponse(active=False, shift=None)
    return ActiveShiftResponse(
        active=True,
        shift=ShiftResponse(
            id=shift.id,
            agent_id=shift.agent_id,
            started_at=shift.started_at,
            ended_at=shift.ended_at,
            active=True,
            created=False,
        ),
    )


@router.post("/agent/shift/start", response_model=ShiftResponse, tags=["location"])
def start_agent_shift(
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> ShiftResponse:
    """Start a shift (idempotent: returns the active shift if one is already open)."""
    return ShiftResponse(**start_shift(db, agent=current_user))


@router.post("/agent/shift/end", response_model=ShiftResponse, tags=["location"])
def end_agent_shift(
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> ShiftResponse:
    """End the active shift so location sharing stops immediately."""
    try:
        return ShiftResponse(**end_shift(db, agent=current_user))
    except LocationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/agent/location", response_model=LocationPingResponse, tags=["location"])
def post_agent_location(
    payload: LocationPingRequest,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> LocationPingResponse:
    """Store a GPS ping while on active shift (max 1 stored ping per 15 seconds)."""
    try:
        result = record_location_ping(
            db,
            agent=current_user,
            latitude=payload.latitude,
            longitude=payload.longitude,
            accuracy_m=payload.accuracy_m,
        )
    except LocationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return LocationPingResponse(**result)


@router.get("/manager/live-locations", response_model=LiveLocationsResponse, tags=["location"])
def read_live_locations(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> LiveLocationsResponse:
    """Return active-shift visible agents and their last ping (LIVE or STALE > 10 min)."""
    return LiveLocationsResponse(**list_live_locations(db, manager=current_user))


@router.get(
    "/manager/agents/{agent_id}/trail",
    response_model=AgentTrailResponse,
    tags=["location"],
)
def read_agent_trail(
    agent_id: int,
    target_date: date | None = Query(default=None, alias="date"),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> AgentTrailResponse:
    """Return one day's visits and pings for an agent in caller scope (404 outside scope)."""
    try:
        result = get_agent_trail(
            db,
            manager=current_user,
            agent_id=agent_id,
            target_date=target_date,
        )
    except LocationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return AgentTrailResponse(**result)
