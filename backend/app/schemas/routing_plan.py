"""Pydantic schemas for Module R suggested visit route plans (straight-line distance only)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class RouteStartPoint(BaseModel):
    """Anchor point used as the start of straight-line leg measurements."""

    source: Literal["ACTIVE_SHIFT_PING", "ASSIGNED_PIN_CODE", "NONE"]
    label: str
    lat: float | None = None
    lng: float | None = None
    pin_code: str | None = None
    recorded_at: datetime | None = None


class RouteStopItem(BaseModel):
    """Single ordered stop in the suggested daily visit route (first name only, masked)."""

    stop_number: int
    case_id: int
    case_reference: str
    first_name: str
    city: str
    pin_code: str
    risk_score: int | None = None
    risk_band: str | None = None
    status: str
    lat: float
    lng: float
    distance_from_prev_km: float
    cumulative_km: float


class RouteUnknownItem(BaseModel):
    """Eligible open FIELD case excluded from ordering because its pin code is unmapped."""

    case_id: int
    case_reference: str
    first_name: str
    city: str
    pin_code: str
    risk_score: int | None = None
    risk_band: str | None = None
    status: str
    reason: str


class RouteTotals(BaseModel):
    """Factual straight-line distance comparison for the exact same mapped cases."""

    stop_count: int
    unknown_count: int
    truncated_count: int
    excluded_disputed: int
    excluded_future_promises: int
    suggested_total_km: float
    current_order_total_km: float
    difference_km: float


class RouteWeights(BaseModel):
    """Active route suggestion configuration used to produce this plan."""

    max_stops: int
    risk_weight: float
    distance_weight: float


class RoutePlanResponse(BaseModel):
    """Complete suggested visit route plan (suggestion only, straight-line haversine distance)."""

    agent_id: int
    agent_name: str
    username: str
    generated_at: datetime
    algorithm: str
    distance_method: str
    disclaimer: str
    start_point: RouteStartPoint
    stops: list[RouteStopItem]
    location_unknown: list[RouteUnknownItem]
    totals: RouteTotals
    weights: RouteWeights
    visit_window_start: str
    visit_window_end: str
    timezone: str
    outside_visit_window: bool
    visit_window_warning: str | None = None
    time_capped: bool = False
