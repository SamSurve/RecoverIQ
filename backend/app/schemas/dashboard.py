"""Pydantic schemas for Module 8B dashboard metrics, map cases, portfolio, and agent progress."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


class DashboardSummaryResponse(BaseModel):
    """Headline KPIs and counts computed strictly from real scoped database rows."""

    from_date: date | None = None
    to_date: date | None = None
    timezone: str
    total_cases: int
    open_cases: int
    total_overdue_amount: Decimal
    confirmed_collected_amount: Decimal
    collection_rate: float | None = None
    collection_rate_formula: str
    collection_rate_note: str | None = None
    cases_by_status: dict[str, int]
    cases_by_channel: dict[str, int]
    open_promises: int
    broken_promises: int
    open_disputes: int


class AgeingBucketItem(BaseModel):
    """Case count and overdue amount for one configured DPD ageing bucket."""

    bucket: str
    count: int
    overdue_amount: Decimal


class DashboardAgeingResponse(BaseModel):
    """DPD ageing distribution using configured dpd_buckets."""

    buckets_spec: str
    total_cases: int
    total_overdue_amount: Decimal
    buckets: list[AgeingBucketItem]


class CostPerRecoveryResponse(BaseModel):
    """Transparent cost-per-recovery calculation with illustrative unit-cost assumptions."""

    assumptions_label: str
    formula: str
    visits: int
    nudges_sent: int
    calls: int
    cost_per_visit: Decimal
    cost_per_nudge: Decimal
    cost_per_call: Decimal
    visit_cost_total: Decimal
    nudge_cost_total: Decimal
    call_cost_total: Decimal
    total_cost: Decimal
    confirmed_collected: Decimal
    cost_per_recovery: Decimal | None = None
    reason: str | None = None


class LeaderboardAgentItem(BaseModel):
    """Single agent row in the real leaderboard (zero-activity agents show zeros)."""

    agent_id: int
    username: str
    full_name: str
    is_active: bool
    open_cases: int
    visits: int
    calls: int
    confirmed_collected: Decimal
    allocated_overdue: Decimal
    promises_kept: int
    promises_broken: int
    recovery_ratio: float


class DashboardAgentsResponse(BaseModel):
    """Sorted leaderboard wrapper for GET /dashboard/agents."""

    sort_by: str
    sort_dir: str
    items: list[LeaderboardAgentItem]
    total: int
    note: str


class ActivityEventItem(BaseModel):
    """Recent activity feed item (borrower first name and masked case ref only)."""

    id: str
    event_type: Literal[
        "VISIT",
        "PAYMENT_CONFIRMED",
        "PROMISE_BROKEN",
        "ESCALATION",
        "DISPUTE_RAISED",
    ]
    timestamp: datetime
    case_id: int
    case_reference: str
    borrower_first_name: str
    summary: str
    actor: str | None = None


class DashboardActivityResponse(BaseModel):
    """Recent activity feed returned by GET /dashboard/activity."""

    items: list[ActivityEventItem]
    total: int


class MapCaseItem(BaseModel):
    """Case marker positioned at approximate pin-code centre (no street geocoding)."""

    case_id: int
    case_reference: str
    borrower_first_name: str
    city: str
    state: str
    pin_code: str
    lat: float
    lng: float
    risk_score: int | None = None
    risk_band: str | None = None
    status: str
    channel: str | None = None
    overdue_amount: Decimal
    is_approximate: bool = True


class DashboardMapCasesResponse(BaseModel):
    """Approximate pin-code case markers for GET /dashboard/map-cases."""

    items: list[MapCaseItem]
    total: int
    unmapped_count: int
    coord_source_note: str


class PortfolioSliceItem(BaseModel):
    """Aggregated portfolio row by city or manager team."""

    label: str
    case_count: int
    open_cases: int
    overdue_amount: Decimal
    confirmed_collected: Decimal
    collection_rate: float | None = None
    agent_count: int | None = None


class DashboardPortfolioResponse(BaseModel):
    """City and team portfolio breakdown for L1_MANAGER and EXECUTIVE."""

    by_city: list[PortfolioSliceItem]
    by_team: list[PortfolioSliceItem]


class AgentProgressResponse(BaseModel):
    """Self-only progress summary and rank for AGENT (no other agents' data)."""

    open_cases: int
    visits_today: int
    calls_today: int
    visits_this_week: int
    calls_this_week: int
    confirmed_collected_this_week: Decimal
    confirmed_collected_total: Decimal
    promises_kept: int
    promises_broken: int
    rank: int | None = None
    total_agents: int
    rank_label: str
    week_start_date: date


class SentimentGroupItem(BaseModel):
    """State or city sentiment aggregate, suppressed when below sentiment_min_notes."""

    label: str
    state: str | None = None
    city: str | None = None
    suppressed: bool
    privacy_message: str | None = None
    note_count: int | None = None
    share_positive: float | None = None
    share_neutral: float | None = None
    share_negative: float | None = None
    average_score: float | None = None
    mood: Literal["POSITIVE", "MIXED", "NEGATIVE"] | None = None
    lat: float | None = None
    lng: float | None = None


class SentimentCaseItem(BaseModel):
    """Latest sentiment label per case in scope (first name and masked ref only, no note text)."""

    case_id: int
    case_reference: str
    borrower_first_name: str
    city: str | None = None
    state: str | None = None
    latest_sentiment: Literal["POSITIVE", "NEUTRAL", "NEGATIVE"]
    latest_language: str
    latest_source: Literal["TYPED", "VOICE"]
    latest_note_at: datetime


class DashboardSentimentResponse(BaseModel):
    """Scoped sentiment aggregation returned by GET /dashboard/sentiment."""

    level: Literal["state", "city", "case"]
    from_date: date | None = None
    to_date: date | None = None
    min_notes: int
    mood_rule: str
    disclaimer: str
    coord_source_note: str
    unmapped_count: int
    groups: list[SentimentGroupItem]
    cases: list[SentimentCaseItem]
