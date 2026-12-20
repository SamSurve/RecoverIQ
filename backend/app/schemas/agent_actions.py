"""Pydantic schemas for Module 5 agent visits, call logs, timeline, and summary."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import CaseStatus
from app.utils.offline import normalize_client_action_id


def _strip_required(value: str, label: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label} cannot be blank.")
    return stripped


class VisitCreateRequest(BaseModel):
    """GPS check-in request body for POST /cases/{id}/visits."""

    latitude: float = Field(..., ge=-90.0, le=90.0, allow_inf_nan=False)
    longitude: float = Field(..., ge=-180.0, le=180.0, allow_inf_nan=False)
    outcome: str = Field(..., min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    client_action_id: str | None = Field(default=None, max_length=64)
    captured_at: datetime | None = None

    @field_validator("outcome")
    @classmethod
    def _validate_outcome(cls, value: str) -> str:
        return _strip_required(value, "Outcome")

    @field_validator("notes")
    @classmethod
    def _normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("client_action_id")
    @classmethod
    def _validate_client_action_id(cls, value: str | None) -> str | None:
        return normalize_client_action_id(value)


class VisitResponse(BaseModel):
    """Persisted visit check-in returned by POST /cases/{id}/visits."""

    id: int
    case_id: int
    agent_id: int
    checkin_time: datetime
    latitude: float
    longitude: float
    outcome: str
    notes: str | None = None
    case_status: CaseStatus
    client_action_id: str | None = None
    captured_at: datetime | None = None
    recorded_offline: bool = False
    duplicate: bool = False


class CallCreateRequest(BaseModel):
    """Call log request body for POST /cases/{id}/calls."""

    outcome: str = Field(..., min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    client_action_id: str | None = Field(default=None, max_length=64)
    captured_at: datetime | None = None

    @field_validator("outcome")
    @classmethod
    def _validate_outcome(cls, value: str) -> str:
        return _strip_required(value, "Outcome")

    @field_validator("notes")
    @classmethod
    def _normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("client_action_id")
    @classmethod
    def _validate_client_action_id(cls, value: str | None) -> str | None:
        return normalize_client_action_id(value)


class CallResponse(BaseModel):
    """Persisted call log returned by POST /cases/{id}/calls."""

    id: int
    case_id: int
    channel: str
    status: str
    outcome: str
    notes: str | None = None
    sent_at: datetime
    client_action_id: str | None = None
    captured_at: datetime | None = None
    recorded_offline: bool = False
    duplicate: bool = False


class TimelineEvent(BaseModel):
    """Single chronological entry in GET /cases/{id}/timeline."""

    id: str
    event_type: Literal["SCORE", "ALLOCATION", "VISIT", "CALL", "PROMISE", "DISPUTE"]
    timestamp: datetime
    title: str
    detail: str
    actor: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class CaseTimelineResponse(BaseModel):
    """Merged, time-ordered case activity trail."""

    case_id: int
    items: list[TimelineEvent]


class AgentSummaryResponse(BaseModel):
    """Live workload and same-day activity counts for the authenticated agent."""

    open_cases: int
    high_risk_count: int
    visits_today: int
    calls_today: int
