"""Pydantic schemas for Module 8B shift-gated agent location tracking."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class ShiftResponse(BaseModel):
    """Shift state returned by shift start/end endpoints."""

    id: int
    agent_id: int
    started_at: datetime
    ended_at: datetime | None = None
    active: bool
    created: bool = False


class ActiveShiftResponse(BaseModel):
    """Current shift status for GET /agent/shift/active."""

    active: bool
    shift: ShiftResponse | None = None


class LocationPingRequest(BaseModel):
    """GPS coordinate ping submitted during an active agent shift."""

    latitude: float = Field(..., ge=-90.0, le=90.0, allow_inf_nan=False)
    longitude: float = Field(..., ge=-180.0, le=180.0, allow_inf_nan=False)
    accuracy_m: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)


class LocationPingResponse(BaseModel):
    """Outcome of POST /agent/location (stored=false when rate-limited within 15s)."""

    stored: bool
    reason: str | None = None
    shift_id: int
    ping_id: int | None = None
    recorded_at: datetime | None = None


class LiveAgentLocationItem(BaseModel):
    """Single active-shift agent entry for GET /manager/live-locations (no history)."""

    agent_id: int
    username: str
    agent_name: str
    shift_id: int
    started_at: datetime
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    has_position: bool
    last_seen: datetime
    minutes_since_ping: int
    last_seen_label: str
    state: Literal["LIVE", "STALE"]
    open_cases: int


class LiveLocationsResponse(BaseModel):
    """Response wrapper for GET /manager/live-locations."""

    checked_at: datetime
    stale_after_minutes: int
    items: list[LiveAgentLocationItem]
    total: int


class TrailPingItem(BaseModel):
    """Single shift GPS ping in GET /manager/agents/{id}/trail."""

    id: int
    shift_id: int
    latitude: float
    longitude: float
    accuracy_m: float | None = None
    recorded_at: datetime


class TrailVisitItem(BaseModel):
    """Visit check-in entry in GET /manager/agents/{id}/trail (no borrower PII)."""

    id: int
    case_id: int
    case_reference: str
    outcome: str
    latitude: float
    longitude: float
    checkin_time: datetime


class AgentTrailResponse(BaseModel):
    """One agent's visits and pings for a specific local date (manager scope only)."""

    agent_id: int
    agent_name: str
    username: str
    date: date
    timezone: str
    pings: list[TrailPingItem]
    visits: list[TrailVisitItem]
