"""Helpers for offline client_action_id validation, timestamps, and duplicate lookups."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TypeVar

from sqlalchemy.orm import Session

OFFLINE_CAPTURE_THRESHOLD_SECONDS = 120

TModel = TypeVar("TModel")


def normalize_client_action_id(value: str | None) -> str | None:
    """Validate and canonicalize an optional UUID client_action_id string."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("client_action_id must be a UUID string.")
    stripped = value.strip()
    if not stripped:
        return None
    try:
        parsed = uuid.UUID(stripped)
    except ValueError as exc:
        raise ValueError("client_action_id must be a valid UUID.") from exc
    return str(parsed)


def normalize_utc(value: datetime | None) -> datetime | None:
    """Convert a datetime to timezone-aware UTC (treating naive inputs as UTC)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_recorded_offline(
    captured_at: datetime | None,
    server_time: datetime | None,
    *,
    threshold_seconds: int = OFFLINE_CAPTURE_THRESHOLD_SECONDS,
) -> bool:
    """Return True when device captured_at trails authoritative server UTC time materially.

    Future device timestamps never override server UTC and return False.
    """
    captured_utc = normalize_utc(captured_at)
    server_utc = normalize_utc(server_time)
    if captured_utc is None or server_utc is None:
        return False
    return (server_utc - captured_utc).total_seconds() > threshold_seconds


def find_existing_by_client_action_id(
    session: Session,
    model: type[TModel],
    client_action_id: str | None,
) -> TModel | None:
    """Return an existing row matching client_action_id, or None."""
    if not client_action_id:
        return None
    return session.query(model).filter(model.client_action_id == client_action_id).first()
