"""Pydantic schemas for Module 5B agent offline sync batches."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_SYNC_BATCH_SIZE = 50


class SyncBatchRequest(BaseModel):
    """Envelope for POST /sync/batch (items validated individually so one bad item never fails the batch)."""

    model_config = ConfigDict(extra="forbid")

    actions: list[Any] = Field(..., max_length=MAX_SYNC_BATCH_SIZE)


class SyncActionResult(BaseModel):
    """Per-action outcome returned by POST /sync/batch (no PII or note text)."""

    client_action_id: str
    type: str | None = None
    case_id: int | None = None
    status: Literal["APPLIED", "DUPLICATE_IGNORED", "REJECTED"]
    entity_id: int | None = None
    server_time: datetime | None = None
    captured_at: datetime | None = None
    recorded_offline: bool = False
    case_status: str | None = None
    reason: str | None = None


class SyncBatchResponse(BaseModel):
    """Aggregate counts and per-action results for POST /sync/batch."""

    total: int
    applied: int
    duplicate_ignored: int
    rejected: int
    results: list[SyncActionResult]
