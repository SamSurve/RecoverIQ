"""Shift-gated agent location tracking, stale detection, trail queries, and retention cleanup.

Privacy invariants:
- Pings are rejected (409) unless the agent has an active shift (ended_at IS NULL).
- Audit entries NEVER contain latitude, longitude, or accuracy coordinates.
- Managers see only agents inside their visible hierarchy tree (get_visible_user_ids).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.core.security import get_visible_user_ids
from app.models.cases import Case
from app.models.engagement import Visit
from app.models.enums import UserRole
from app.models.governance import ConfigSetting
from app.models.tracking import AgentLocation, AgentShift
from app.models.users import User
from app.services.allocation import OPEN_CASE_STATUSES
from app.services.audit import log_action

logger = logging.getLogger("recoveriq.location")

PING_RATE_LIMIT_SECONDS = 15
STALE_AFTER_MINUTES = 10
DEFAULT_LOCATION_RETENTION_DAYS = 7
DEFAULT_TIMEZONE = "Asia/Kolkata"


class LocationError(ValueError):
    """Domain error carrying an HTTP status code for shift and location endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return utc_now()
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _get_timezone(session: Session) -> ZoneInfo:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == "timezone").first()
    tz_name = str(row[0]).strip() if row and row[0] else DEFAULT_TIMEZONE
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def get_location_retention_days(session: Session) -> int:
    """Read location_retention_days config (default 7, minimum 1)."""
    row = (
        session.query(ConfigSetting.value)
        .filter(ConfigSetting.key == "location_retention_days")
        .first()
    )
    if row is None or not str(row[0]).strip():
        return DEFAULT_LOCATION_RETENTION_DAYS
    try:
        return max(1, int(str(row[0]).strip()))
    except ValueError:
        return DEFAULT_LOCATION_RETENTION_DAYS


def _serialize_shift(shift: AgentShift, *, created: bool = False) -> dict[str, Any]:
    return {
        "id": shift.id,
        "agent_id": shift.agent_id,
        "started_at": _as_utc(shift.started_at),
        "ended_at": _as_utc(shift.ended_at) if shift.ended_at is not None else None,
        "active": shift.ended_at is None,
        "created": created,
    }


def get_active_shift(session: Session, *, agent_id: int) -> AgentShift | None:
    """Return the agent's current active shift (ended_at IS NULL), if any."""
    return (
        session.query(AgentShift)
        .filter(AgentShift.agent_id == agent_id, AgentShift.ended_at.is_(None))
        .order_by(AgentShift.id.desc())
        .first()
    )


def start_shift(session: Session, *, agent: User) -> dict[str, Any]:
    """Start an agent shift; idempotently returns the existing active shift if already started."""
    existing = get_active_shift(session, agent_id=agent.id)
    if existing is not None:
        return _serialize_shift(existing, created=False)

    now = utc_now()
    shift = AgentShift(agent_id=agent.id, started_at=now, ended_at=None)
    session.add(shift)
    session.flush()
    log_action(
        session,
        action="SHIFT_STARTED",
        entity_type="agent_shift",
        entity_id=str(shift.id),
        actor_id=agent.id,
        actor_role=agent.role.value,
        details={"shift_id": shift.id, "agent_id": agent.id},
    )
    session.commit()
    return _serialize_shift(shift, created=True)


def end_shift(session: Session, *, agent: User) -> dict[str, Any]:
    """End the agent's active shift and record SHIFT_ENDED (no coordinates)."""
    active = get_active_shift(session, agent_id=agent.id)
    if active is None:
        raise LocationError(409, "No active shift to end.")

    now = utc_now()
    active.ended_at = now
    session.flush()
    log_action(
        session,
        action="SHIFT_ENDED",
        entity_type="agent_shift",
        entity_id=str(active.id),
        actor_id=agent.id,
        actor_role=agent.role.value,
        details={"shift_id": active.id, "agent_id": agent.id},
    )
    session.commit()
    return _serialize_shift(active, created=False)


def record_location_ping(
    session: Session,
    *,
    agent: User,
    latitude: float,
    longitude: float,
    accuracy_m: float | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Store one GPS ping if on active shift and outside the 15s per-agent rate limit."""
    active = get_active_shift(session, agent_id=agent.id)
    if active is None:
        raise LocationError(409, "No active shift. Start a shift before sharing your location.")

    ts = _as_utc(now) if now is not None else utc_now()
    last_ping = (
        session.query(AgentLocation)
        .filter(AgentLocation.agent_id == agent.id)
        .order_by(AgentLocation.recorded_at.desc(), AgentLocation.id.desc())
        .first()
    )
    if last_ping is not None:
        elapsed = (ts - _as_utc(last_ping.recorded_at)).total_seconds()
        if elapsed < PING_RATE_LIMIT_SECONDS:
            return {
                "stored": False,
                "reason": f"Rate limited: at most one ping per {PING_RATE_LIMIT_SECONDS} seconds.",
                "shift_id": active.id,
                "ping_id": None,
                "recorded_at": None,
            }

    ping = AgentLocation(
        agent_id=agent.id,
        shift_id=active.id,
        latitude=float(latitude),
        longitude=float(longitude),
        accuracy_m=float(accuracy_m) if accuracy_m is not None else None,
        recorded_at=ts,
    )
    session.add(ping)
    session.commit()
    return {
        "stored": True,
        "reason": None,
        "shift_id": active.id,
        "ping_id": ping.id,
        "recorded_at": _as_utc(ping.recorded_at),
    }


def list_live_locations(
    session: Session,
    *,
    manager: User,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return active-shift agents inside manager scope with latest ping and LIVE/STALE status."""
    checked_at = _as_utc(now) if now is not None else utc_now()
    visible_ids = get_visible_user_ids(session, manager)
    if not visible_ids:
        return {
            "checked_at": checked_at,
            "stale_after_minutes": STALE_AFTER_MINUTES,
            "items": [],
            "total": 0,
        }

    active_rows = (
        session.query(AgentShift, User)
        .join(User, AgentShift.agent_id == User.id)
        .filter(
            AgentShift.ended_at.is_(None),
            User.role == UserRole.AGENT,
            User.id.in_(visible_ids),
        )
        .order_by(User.full_name.asc(), User.id.asc())
        .all()
    )
    # Keep newest active shift per agent defensively.
    latest_shift_by_agent: dict[int, tuple[AgentShift, User]] = {}
    for shift, agent in active_rows:
        prev = latest_shift_by_agent.get(agent.id)
        if prev is None or shift.id > prev[0].id:
            latest_shift_by_agent[agent.id] = (shift, agent)

    agent_ids = list(latest_shift_by_agent.keys())
    if not agent_ids:
        return {
            "checked_at": checked_at,
            "stale_after_minutes": STALE_AFTER_MINUTES,
            "items": [],
            "total": 0,
        }

    open_counts = {
        int(aid): int(cnt)
        for aid, cnt in session.query(Case.assigned_agent_id, func.count(Case.id))
        .filter(
            Case.assigned_agent_id.in_(agent_ids),
            Case.status.in_(OPEN_CASE_STATUSES),
        )
        .group_by(Case.assigned_agent_id)
        .all()
        if aid is not None
    }

    last_ping_by_agent: dict[int, AgentLocation] = {}
    for agent_id, (shift, _agent) in latest_shift_by_agent.items():
        ping = (
            session.query(AgentLocation)
            .filter(
                AgentLocation.agent_id == agent_id,
                AgentLocation.shift_id == shift.id,
            )
            .order_by(AgentLocation.recorded_at.desc(), AgentLocation.id.desc())
            .first()
        )
        if ping is not None:
            last_ping_by_agent[agent_id] = ping

    items: list[dict[str, Any]] = []
    for agent_id, (shift, agent) in latest_shift_by_agent.items():
        ping = last_ping_by_agent.get(agent_id)
        if ping is None:
            ref_ts = _as_utc(shift.started_at)
            age_secs = max(0.0, (checked_at - ref_ts).total_seconds())
            mins = int(age_secs // 60)
            items.append(
                {
                    "agent_id": agent.id,
                    "username": agent.username,
                    "agent_name": agent.full_name,
                    "shift_id": shift.id,
                    "started_at": _as_utc(shift.started_at),
                    "latitude": None,
                    "longitude": None,
                    "accuracy_m": None,
                    "has_position": False,
                    "last_seen": ref_ts,
                    "minutes_since_ping": mins,
                    "last_seen_label": "No GPS ping yet",
                    "state": "STALE",
                    "open_cases": open_counts.get(agent.id, 0),
                }
            )
            continue

        last_seen = _as_utc(ping.recorded_at)
        age_secs = max(0.0, (checked_at - last_seen).total_seconds())
        mins = int(age_secs // 60)
        is_stale = age_secs > (STALE_AFTER_MINUTES * 60)
        label = f"last seen {mins} min ago" if mins >= 1 else "last seen just now"
        items.append(
            {
                "agent_id": agent.id,
                "username": agent.username,
                "agent_name": agent.full_name,
                "shift_id": shift.id,
                "started_at": _as_utc(shift.started_at),
                "latitude": ping.latitude,
                "longitude": ping.longitude,
                "accuracy_m": ping.accuracy_m,
                "has_position": True,
                "last_seen": last_seen,
                "minutes_since_ping": mins,
                "last_seen_label": label,
                "state": "STALE" if is_stale else "LIVE",
                "open_cases": open_counts.get(agent.id, 0),
            }
        )

    return {
        "checked_at": checked_at,
        "stale_after_minutes": STALE_AFTER_MINUTES,
        "items": items,
        "total": len(items),
    }


def get_agent_trail(
    session: Session,
    *,
    manager: User,
    agent_id: int,
    target_date: date | None = None,
) -> dict[str, Any]:
    """Return one day's visits and pings for an agent in manager scope (404 outside scope)."""
    visible_ids = get_visible_user_ids(session, manager)
    agent = (
        session.query(User)
        .filter(User.id == agent_id, User.role == UserRole.AGENT)
        .first()
    )
    if agent is None or agent.id not in visible_ids:
        raise LocationError(404, "Agent not found.")

    tz = _get_timezone(session)
    local_day = target_date or utc_now().astimezone(tz).date()
    start_utc = datetime.combine(local_day, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
    end_utc = datetime.combine(local_day + timedelta(days=1), time(0, 0), tzinfo=tz).astimezone(
        timezone.utc
    )

    pings = (
        session.query(AgentLocation)
        .filter(
            AgentLocation.agent_id == agent.id,
            AgentLocation.recorded_at >= start_utc,
            AgentLocation.recorded_at < end_utc,
        )
        .order_by(AgentLocation.recorded_at.asc(), AgentLocation.id.asc())
        .all()
    )
    visits = (
        session.query(Visit)
        .filter(
            Visit.agent_id == agent.id,
            Visit.checkin_time >= start_utc,
            Visit.checkin_time < end_utc,
        )
        .order_by(Visit.checkin_time.asc(), Visit.id.asc())
        .all()
    )

    # Audit carries IDs, date, and counts only — NEVER coordinates.
    log_action(
        session,
        action="LOCATION_VIEWED",
        entity_type="user",
        entity_id=str(agent.id),
        actor_id=manager.id,
        actor_role=manager.role.value,
        details={
            "agent_id": agent.id,
            "date": local_day.isoformat(),
            "ping_count": len(pings),
            "visit_count": len(visits),
        },
    )
    session.commit()

    return {
        "agent_id": agent.id,
        "agent_name": agent.full_name,
        "username": agent.username,
        "date": local_day,
        "timezone": tz.key,
        "pings": [
            {
                "id": p.id,
                "shift_id": p.shift_id,
                "latitude": p.latitude,
                "longitude": p.longitude,
                "accuracy_m": p.accuracy_m,
                "recorded_at": _as_utc(p.recorded_at),
            }
            for p in pings
        ],
        "visits": [
            {
                "id": v.id,
                "case_id": v.case_id,
                "case_reference": f"CASE-{v.case_id:04d}",
                "outcome": v.outcome,
                "latitude": v.latitude,
                "longitude": v.longitude,
                "checkin_time": _as_utc(v.checkin_time),
            }
            for v in visits
        ],
    }


def cleanup_old_locations(
    session: Session,
    *,
    retention_days: int | None = None,
    now: datetime | None = None,
) -> int:
    """Delete agent_locations rows older than location_retention_days and return count deleted."""
    effective_days = (
        max(1, int(retention_days))
        if retention_days is not None
        else get_location_retention_days(session)
    )
    cutoff = (_as_utc(now) if now is not None else utc_now()) - timedelta(days=effective_days)

    deleted = (
        session.query(AgentLocation)
        .filter(AgentLocation.recorded_at < cutoff)
        .delete(synchronize_session=False)
    )
    if deleted:
        log_action(
            session,
            action="LOCATIONS_PRUNED",
            entity_type="agent_location",
            entity_id=None,
            actor_id=None,
            actor_role="SYSTEM_SCHEDULER",
            details={"retention_days": effective_days, "deleted_count": int(deleted)},
        )
        session.commit()
    else:
        session.rollback()
    return int(deleted)
