"""Pydantic schemas for Module 9B learning loop, outcomes, rescoring, and next actions."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ScoreBandOutcomeRow(BaseModel):
    """Aggregated confirmed outcomes for one computed risk score band."""

    band: str
    sample_size: int
    decided_count: int
    has_min_sample: bool
    counts: dict[str, int]
    rates: dict[str, float]


class FactorBucketOutcome(BaseModel):
    """Aggregated confirmed outcomes for high vs low exposure on one scoring factor."""

    bucket: str
    label: str
    sample_size: int
    decided_count: int
    positive_count: int
    negative_count: int
    bad_rate: float | None = None
    counts: dict[str, int]
    rates: dict[str, float]


class FactorOutcomeSummary(BaseModel):
    """Outcome separation view for one allowed rule-based scoring factor."""

    factor: str
    label: str
    current_weight: float
    cap: float
    buckets: list[FactorBucketOutcome]
    separation: float | None = None
    has_min_contrast: bool


class LearningOutcomesResponse(BaseModel):
    """Outcome distribution response returned by GET /learning/outcomes."""

    model_version: str
    active_weights: dict[str, float]
    weight_caps: dict[str, float]
    min_cases: int
    total_cases: int
    decided_cases: int
    enough_data: bool
    message: str
    overall_counts: dict[str, int]
    by_score_band: list[ScoreBandOutcomeRow]
    by_factor: list[FactorOutcomeSummary]


class ScoringSuggestionItem(BaseModel):
    """One persisted rule-weight tuning suggestion (zero PII)."""

    id: int
    factor: str
    factor_label: str
    current_weight: float
    proposed_weight: float
    delta: float
    delta_pct: float
    evidence: dict[str, Any]
    status: Literal["PENDING", "APPROVED", "REJECTED"]
    created_at: datetime
    decided_by: int | None = None
    decided_by_name: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None


class ScoringSuggestionListResponse(BaseModel):
    """Response wrapper for GET /learning/suggestions."""

    model_version: str
    active_weights: dict[str, float]
    items: list[ScoringSuggestionItem]
    total: int


class LearningRunResponse(BaseModel):
    """Summary returned by POST /learning/run."""

    enough_data: bool
    min_cases: int
    decided_cases: int
    model_version: str
    created_count: int
    superseded_count: int
    message: str
    suggestions: list[ScoringSuggestionItem]


class SuggestionDecisionRequest(BaseModel):
    """Required payload for POST /learning/suggestions/{id}/decide."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVE", "REJECT"]
    note: str = Field(..., min_length=3, max_length=500)


class SuggestionDecisionResponse(BaseModel):
    """Response returned after approving or rejecting a suggestion."""

    suggestion: ScoringSuggestionItem
    model_version: str
    weights_changed: bool


class BandMoveItem(BaseModel):
    """One masked case reference that changed risk band during rescoring."""

    case_reference: str
    old_score: int | None = None
    new_score: int
    old_band: str | None = None
    new_band: str


class RescoreResponse(BaseModel):
    """Summary returned by POST /learning/rescore."""

    model_version: str
    rescored_count: int
    skipped_closed_count: int
    moved_bands_count: int
    band_moves: list[BandMoveItem]


class NextActionItem(BaseModel):
    """One read-only rule-based next-best-action hint."""

    rule_id: str
    priority: Literal["HIGH", "MEDIUM", "LOW"]
    action: str
    reason: str
    evidence: dict[str, Any]


class NextActionsResponse(BaseModel):
    """Response returned by GET /cases/{id}/next-actions."""

    case_id: int
    case_reference: str
    suggestions: list[NextActionItem]
    disclaimer: str
