"""Pydantic schemas for Module 4 routing, allocation, reassignment, and config APIs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import CaseStatus


class UnassignedRunItem(BaseModel):
    """FIELD case left unassigned during POST /allocation/run with reason code."""

    case_id: int
    pin_code: str
    dpd_bucket: str
    risk_score: int | None = None
    reason: str


class AllocationRunResponse(BaseModel):
    """Summary returned by POST /allocation/run (and optional intake auto_route)."""

    routed_field: int
    routed_digital: int
    allocated: int
    unassigned: list[UnassignedRunItem]


class ReassignRequest(BaseModel):
    """Body for POST /cases/{id}/reassign."""

    agent_id: int = Field(..., ge=1)
    reason: str = Field(..., min_length=1, max_length=255)

    @field_validator("reason")
    @classmethod
    def _reject_blank_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Reason cannot be blank.")
        return stripped


class ReassignResponse(BaseModel):
    """Outcome returned after appending a reassignment record."""

    case_id: int
    previous_agent_id: int | None = None
    agent_id: int
    agent_username: str
    status: CaseStatus
    allocation_id: int
    reason: str
    created_at: datetime


class AgentWorkloadItem(BaseModel):
    """Open workload and DPD bucket breakdown for one active visible agent."""

    agent_id: int
    username: str
    full_name: str
    open_cases: int
    capacity: int
    available: int
    utilization_pct: float
    performance_score: float
    pin_codes: list[str]
    dpd_buckets: dict[str, int]


class WorkloadResponse(BaseModel):
    """Response wrapper for GET /allocation/workload."""

    max_cases_per_agent: int
    agents: list[AgentWorkloadItem]


class UnassignedCaseItem(BaseModel):
    """Unassigned FIELD case returned by GET /allocation/unassigned."""

    case_id: int
    status: CaseStatus
    risk_score: int | None = None
    pin_code: str
    city: str
    dpd: int
    dpd_bucket: str
    overdue_amount: Decimal
    reason: str


class UnassignedCasesResponse(BaseModel):
    """Response wrapper for GET /allocation/unassigned."""

    items: list[UnassignedCaseItem]
    total: int


class AllocationHistoryItem(BaseModel):
    """Single immutable row from the allocations history table."""

    id: int
    case_id: int
    agent_id: int
    agent_username: str | None = None
    allocated_by: int | None = None
    allocated_by_username: str | None = None
    reason: str
    created_at: datetime


class CaseAllocationsResponse(BaseModel):
    """Allocation history wrapper returned by GET /cases/{id}/allocations."""

    case_id: int
    items: list[AllocationHistoryItem]


class RoutingConfigResponse(BaseModel):
    """Active routing and allocation parameters returned by GET/PUT /config/routing."""

    field_score_threshold: int
    max_cases_per_agent: int
    dpd_buckets: str


class RoutingConfigUpdateRequest(BaseModel):
    """Validated update payload for PUT /config/routing."""

    field_score_threshold: int | None = Field(default=None, ge=0, le=100)
    max_cases_per_agent: int | None = Field(default=None, ge=1, le=500)


class AgentDirectoryItem(BaseModel):
    """Team agent summary for manager reassign dropdowns (no contact details)."""

    id: int
    username: str
    full_name: str
    pin_codes: list[str]
    is_active: bool
    open_cases: int
    capacity: int


class AgentDirectoryResponse(BaseModel):
    """Response wrapper for GET /agents."""

    items: list[AgentDirectoryItem]
    total: int
