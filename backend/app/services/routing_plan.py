"""Suggested daily visit route planner using straight-line (haversine) distance.

HONESTY & SAFETY NOTES:
- Suggestion only: NEVER automatically assigns cases, schedules visits, or modifies case status.
- Distance is straight-line (haversine) km between approximate pin-code centre points from
  backend/seed/pincode_coords.csv — NOT road routing and NOT traffic aware.
- Do NOT claim fuel, time, or cost savings from this ordering. Only the measured straight-line
  distance of the current worklist order vs the suggested order is reported.
- Deterministic for identical inputs.
"""

from __future__ import annotations

import math
import time as monotonic_time
from datetime import datetime, time, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session, joinedload

from app.core.database import utc_now
from app.core.security import get_visible_user_ids
from app.models.cases import Case
from app.models.engagement import Promise
from app.models.enums import CaseChannel, CaseStatus, PromiseStatus, UserRole
from app.models.governance import DEFAULT_CONFIG_SETTINGS, ConfigSetting
from app.models.tracking import AgentLocation, AgentShift
from app.models.users import LoanAccount, User
from app.services.audit import log_action
from app.services.location import STALE_AFTER_MINUTES
from app.services.metrics import load_pincode_coords
from app.services.nudges import (
    DEFAULT_QUIET_HOURS_END,
    DEFAULT_QUIET_HOURS_START,
    _parse_clock_time,
    is_quiet_hours,
)
from app.services.overrides import get_active_override_map, get_effective_score
from app.services.scoring import get_score_band

EARTH_RADIUS_KM = 6371.0088
ROUTE_TIME_CAP_SECONDS = 1.0
DEFAULT_TIMEZONE = "Asia/Kolkata"
DEFAULT_ROUTE_MAX_STOPS = 25
DEFAULT_ROUTE_RISK_WEIGHT = 1.0
DEFAULT_ROUTE_DISTANCE_WEIGHT = 1.0

ROUTE_DISCLAIMER = (
    "Suggestion only. Straight-line (haversine) distance between approximate pin-code centres, "
    "not road routing and not traffic aware."
)

EXCLUDED_CASE_STATUSES: tuple[CaseStatus, ...] = (
    CaseStatus.PAID,
    CaseStatus.CLOSED,
    CaseStatus.DISPUTED,
)


class RoutePlanError(ValueError):
    """Domain error carrying an HTTP status code for route plan endpoints."""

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


def _first_name(full_name: str | None) -> str:
    cleaned = (full_name or "").strip()
    return cleaned.split()[0] if cleaned else "Borrower"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return great-circle straight-line distance in km between two WGS84 coordinates.

    This is straight-line distance only — NOT driving/road distance and NOT traffic aware.
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.asin(min(1.0, math.sqrt(max(0.0, a))))
    return EARTH_RADIUS_KM * c


def _read_route_config(session: Session) -> dict[str, Any]:
    keys = (
        "route_max_stops",
        "route_risk_weight",
        "route_distance_weight",
        "quiet_hours_start",
        "quiet_hours_end",
        "timezone",
    )
    rows = {
        str(k): str(v).strip()
        for k, v in session.query(ConfigSetting.key, ConfigSetting.value)
        .filter(ConfigSetting.key.in_(keys))
        .all()
    }

    def _safe_int(key: str, default: int, *, minimum: int, maximum: int) -> int:
        raw = rows.get(key, DEFAULT_CONFIG_SETTINGS.get(key, str(default)))
        try:
            return max(minimum, min(maximum, int(raw)))
        except ValueError:
            return default

    def _safe_float(key: str, default: float, *, minimum: float, maximum: float) -> float:
        raw = rows.get(key, DEFAULT_CONFIG_SETTINGS.get(key, str(default)))
        try:
            parsed = float(raw)
        except ValueError:
            return default
        if not math.isfinite(parsed):
            return default
        return max(minimum, min(maximum, parsed))

    tz_name = rows.get("timezone") or DEFAULT_TIMEZONE
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(DEFAULT_TIMEZONE)

    quiet_start_str = rows.get("quiet_hours_start") or DEFAULT_QUIET_HOURS_START
    quiet_end_str = rows.get("quiet_hours_end") or DEFAULT_QUIET_HOURS_END
    return {
        "max_stops": _safe_int("route_max_stops", DEFAULT_ROUTE_MAX_STOPS, minimum=1, maximum=100),
        "risk_weight": _safe_float("route_risk_weight", DEFAULT_ROUTE_RISK_WEIGHT, minimum=0.0, maximum=10.0),
        "distance_weight": _safe_float(
            "route_distance_weight",
            DEFAULT_ROUTE_DISTANCE_WEIGHT,
            minimum=0.0,
            maximum=10.0,
        ),
        "quiet_hours_start": _parse_clock_time(quiet_start_str, DEFAULT_QUIET_HOURS_START),
        "quiet_hours_end": _parse_clock_time(quiet_end_str, DEFAULT_QUIET_HOURS_END),
        "quiet_hours_start_str": quiet_start_str,
        "quiet_hours_end_str": quiet_end_str,
        "tz": tz,
    }


def _resolve_start_point(
    session: Session,
    *,
    agent: User,
    pincode_coords: dict[str, tuple[float, float]],
    now_utc: datetime,
) -> dict[str, Any]:
    """Use latest fresh active-shift ping if within STALE_AFTER_MINUTES, else first mapped pin code."""
    active_shift = (
        session.query(AgentShift)
        .filter(AgentShift.agent_id == agent.id, AgentShift.ended_at.is_(None))
        .order_by(AgentShift.id.desc())
        .first()
    )
    if active_shift is not None:
        latest_ping = (
            session.query(AgentLocation)
            .filter(
                AgentLocation.agent_id == agent.id,
                AgentLocation.shift_id == active_shift.id,
            )
            .order_by(AgentLocation.recorded_at.desc(), AgentLocation.id.desc())
            .first()
        )
        if latest_ping is not None:
            recorded = _as_utc(latest_ping.recorded_at)
            age_secs = (now_utc - recorded).total_seconds()
            if age_secs <= STALE_AFTER_MINUTES * 60:
                return {
                    "source": "ACTIVE_SHIFT_PING",
                    "label": "Latest active-shift GPS ping",
                    "lat": float(latest_ping.latitude),
                    "lng": float(latest_ping.longitude),
                    "pin_code": None,
                    "recorded_at": recorded,
                }

    for raw_pin in agent.pin_codes or []:
        pin = str(raw_pin).strip()
        coord = pincode_coords.get(pin)
        if coord is not None:
            return {
                "source": "ASSIGNED_PIN_CODE",
                "label": f"Assigned pin code {pin} centre (approximate)",
                "lat": float(coord[0]),
                "lng": float(coord[1]),
                "pin_code": pin,
                "recorded_at": None,
            }

    return {
        "source": "NONE",
        "label": "First stop (no fresh shift ping or mapped assigned pin code)",
        "lat": None,
        "lng": None,
        "pin_code": None,
        "recorded_at": None,
    }


def _compute_sequence_legs(
    stops: list[dict[str, Any]],
    start_coord: tuple[float, float] | None,
) -> tuple[list[float], float]:
    """Compute straight-line km per leg rounded to 2 dp and return exact sum of rounded legs."""
    legs: list[float] = []
    prev = start_coord
    for stop in stops:
        curr = (float(stop["lat"]), float(stop["lng"]))
        dist = 0.0 if prev is None else round(haversine_km(prev[0], prev[1], curr[0], curr[1]), 2)
        legs.append(dist)
        prev = curr
    return legs, round(sum(legs), 2)


def _route_cost(
    seq: list[int],
    *,
    dist_matrix: list[list[float]],
    start_dists: list[float] | None,
    scores: list[float],
    d_scale: float,
    risk_weight: float,
    distance_weight: float,
) -> float:
    k = len(seq)
    if k == 0:
        return 0.0
    total_dist = start_dists[seq[0]] if start_dists is not None else 0.0
    for idx in range(1, k):
        total_dist += dist_matrix[seq[idx - 1]][seq[idx]]
    # Earlier positions (smaller idx) carry lower penalty, keeping higher-risk stops earlier.
    priority_penalty = sum((idx / k) * (scores[node] / 100.0) for idx, node in enumerate(seq))
    return distance_weight * (total_dist / d_scale) + risk_weight * priority_penalty


def order_stops_priority_nn_2opt(
    stops: list[dict[str, Any]],
    start_coord: tuple[float, float] | None,
    *,
    risk_weight: float = DEFAULT_ROUTE_RISK_WEIGHT,
    distance_weight: float = DEFAULT_ROUTE_DISTANCE_WEIGHT,
    time_cap_seconds: float = ROUTE_TIME_CAP_SECONDS,
) -> tuple[list[dict[str, Any]], bool]:
    """Order stops deterministically via priority-weighted nearest neighbour + 2-opt pass.

    Expects `stops` pre-sorted in current worklist priority order:
    (effective_score DESC, dpd DESC, overdue_amount DESC, case_id ASC).
    """
    n = len(stops)
    if n <= 1:
        return list(stops), False

    coords = [(float(s["lat"]), float(s["lng"])) for s in stops]
    scores = [float(s["risk_score"] if s["risk_score"] is not None else 0) for s in stops]

    dist_matrix: list[list[float]] = [[0.0] * n for _ in range(n)]
    max_dist = 0.0
    for i in range(n):
        for j in range(i + 1, n):
            d = haversine_km(coords[i][0], coords[i][1], coords[j][0], coords[j][1])
            dist_matrix[i][j] = d
            dist_matrix[j][i] = d
            if d > max_dist:
                max_dist = d

    start_dists: list[float] | None = None
    if start_coord is not None:
        start_dists = [haversine_km(start_coord[0], start_coord[1], c[0], c[1]) for c in coords]
        if start_dists:
            max_dist = max(max_dist, max(start_dists))

    d_scale = max(1.0, max_dist)

    def _tie_key(idx: int) -> tuple[Any, ...]:
        s = stops[idx]
        return (
            -float(s["risk_score"] if s["risk_score"] is not None else 0),
            -int(s.get("dpd", 0)),
            -Decimal(str(s.get("overdue_amount", "0"))),
            int(s["case_id"]),
        )

    # Phase 1: Deterministic priority-weighted nearest neighbour.
    remaining = list(range(n))
    route_idx: list[int] = []
    if start_coord is None:
        first = min(remaining, key=_tie_key)
        route_idx.append(first)
        remaining.remove(first)

    while remaining:
        if not route_idx:
            assert start_dists is not None
            next_idx = min(
                remaining,
                key=lambda j: (
                    distance_weight * (start_dists[j] / d_scale)
                    + risk_weight * ((100.0 - scores[j]) / 100.0),
                    _tie_key(j),
                ),
            )
        else:
            last = route_idx[-1]
            next_idx = min(
                remaining,
                key=lambda j: (
                    distance_weight * (dist_matrix[last][j] / d_scale)
                    + risk_weight * ((100.0 - scores[j]) / 100.0),
                    _tie_key(j),
                ),
            )
        route_idx.append(next_idx)
        remaining.remove(next_idx)

    # Phase 2: Deterministic 2-opt improvement pass bounded by monotonic time budget.
    deadline = monotonic_time.monotonic() + max(0.05, float(time_cap_seconds))
    time_capped = False
    best_cost = _route_cost(
        route_idx,
        dist_matrix=dist_matrix,
        start_dists=start_dists,
        scores=scores,
        d_scale=d_scale,
        risk_weight=risk_weight,
        distance_weight=distance_weight,
    )

    improved = True
    while improved:
        improved = False
        if monotonic_time.monotonic() >= deadline:
            time_capped = True
            break
        for i in range(n - 1):
            if monotonic_time.monotonic() >= deadline:
                time_capped = True
                break
            for j in range(i + 1, n):
                if monotonic_time.monotonic() >= deadline:
                    time_capped = True
                    break
                candidate = route_idx[:i] + list(reversed(route_idx[i : j + 1])) + route_idx[j + 1 :]
                cand_cost = _route_cost(
                    candidate,
                    dist_matrix=dist_matrix,
                    start_dists=start_dists,
                    scores=scores,
                    d_scale=d_scale,
                    risk_weight=risk_weight,
                    distance_weight=distance_weight,
                )
                if cand_cost < best_cost - 1e-9:
                    route_idx = candidate
                    best_cost = cand_cost
                    improved = True
            if time_capped:
                break

    return [stops[idx] for idx in route_idx], time_capped


def build_agent_route_plan(
    session: Session,
    *,
    agent: User,
    now: datetime | None = None,
    pincode_coords_override: dict[str, tuple[float, float]] | None = None,
    time_cap_seconds: float = ROUTE_TIME_CAP_SECONDS,
) -> dict[str, Any]:
    """Build a suggested straight-line daily visit plan for one agent's open FIELD cases."""
    now_utc = _as_utc(now) if now is not None else utc_now()
    cfg = _read_route_config(session)
    tz: ZoneInfo = cfg["tz"]
    local_dt = now_utc.astimezone(tz)
    local_today = local_dt.date()

    outside_window, _ = is_quiet_hours(
        now_utc,
        start=cfg["quiet_hours_start"],
        end=cfg["quiet_hours_end"],
        tz=tz,
    )
    window_start = cfg["quiet_hours_end_str"]
    window_end = cfg["quiet_hours_start_str"]
    visit_window_warning = (
        f"Current local time ({local_dt.strftime('%H:%M')} {tz.key}) is outside the allowed "
        f"visit window ({window_start}-{window_end} {tz.key}). Plan is shown for preparation only; "
        "do not visit during quiet hours."
        if outside_window
        else None
    )

    pincode_coords = (
        pincode_coords_override
        if pincode_coords_override is not None
        else load_pincode_coords()
    )
    start_point = _resolve_start_point(
        session,
        agent=agent,
        pincode_coords=pincode_coords,
        now_utc=now_utc,
    )
    start_coord = (
        (float(start_point["lat"]), float(start_point["lng"]))
        if start_point["lat"] is not None and start_point["lng"] is not None
        else None
    )

    all_field_cases = (
        session.query(Case)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(
            Case.assigned_agent_id == agent.id,
            Case.channel == CaseChannel.FIELD,
        )
        .order_by(Case.id.asc())
        .all()
    )

    case_ids = [c.id for c in all_field_cases]
    future_promise_case_ids: set[int] = set()
    if case_ids:
        future_rows = (
            session.query(Promise.case_id)
            .filter(
                Promise.case_id.in_(case_ids),
                Promise.status == PromiseStatus.OPEN,
                Promise.promised_date > local_today,
            )
            .distinct()
            .all()
        )
        future_promise_case_ids = {int(row[0]) for row in future_rows}

    override_map = get_active_override_map(session, case_ids, now=now_utc) if case_ids else {}

    excluded_disputed = 0
    excluded_future_promises = 0
    eligible_rows: list[dict[str, Any]] = []
    for case in all_field_cases:
        if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
            continue
        if case.status == CaseStatus.DISPUTED:
            excluded_disputed += 1
            continue
        if case.id in future_promise_case_ids:
            excluded_future_promises += 1
            continue

        borrower = case.account.borrower
        eff_score = get_effective_score(case, override_map.get(case.id))
        band = get_score_band(eff_score) if eff_score is not None else None
        pin = (borrower.pin_code or "").strip()
        eligible_rows.append(
            {
                "case_id": case.id,
                "case_reference": f"CASE-{case.id:04d}",
                "first_name": _first_name(borrower.full_name),
                "city": borrower.city,
                "pin_code": pin,
                "risk_score": eff_score,
                "risk_band": band,
                "status": case.status.value,
                "dpd": int(case.account.dpd or 0),
                "overdue_amount": Decimal(str(case.account.overdue_amount or 0)),
            }
        )

    # Match GET /cases default worklist ordering deterministically.
    eligible_rows.sort(
        key=lambda r: (
            -(int(r["risk_score"]) if r["risk_score"] is not None else -1),
            -int(r["dpd"]),
            -r["overdue_amount"],
            int(r["case_id"]),
        )
    )

    mappable_all: list[dict[str, Any]] = []
    location_unknown: list[dict[str, Any]] = []
    for row in eligible_rows:
        coord = pincode_coords.get(row["pin_code"])
        if coord is None:
            location_unknown.append(
                {
                    "case_id": row["case_id"],
                    "case_reference": row["case_reference"],
                    "first_name": row["first_name"],
                    "city": row["city"],
                    "pin_code": row["pin_code"],
                    "risk_score": row["risk_score"],
                    "risk_band": row["risk_band"],
                    "status": row["status"],
                    "reason": "Pin code centre not found in coordinate file.",
                }
            )
            continue
        mappable_all.append(
            {
                **row,
                "lat": float(coord[0]),
                "lng": float(coord[1]),
            }
        )

    max_stops = int(cfg["max_stops"])
    truncated_count = max(0, len(mappable_all) - max_stops)
    current_order_stops = mappable_all[:max_stops]

    _, current_order_total_km = _compute_sequence_legs(current_order_stops, start_coord)
    ordered_stops, time_capped = order_stops_priority_nn_2opt(
        current_order_stops,
        start_coord,
        risk_weight=float(cfg["risk_weight"]),
        distance_weight=float(cfg["distance_weight"]),
        time_cap_seconds=time_cap_seconds,
    )
    suggested_legs, suggested_total_km = _compute_sequence_legs(ordered_stops, start_coord)

    stops_out: list[dict[str, Any]] = []
    cumulative = 0.0
    for idx, (stop, leg_km) in enumerate(zip(ordered_stops, suggested_legs), start=1):
        cumulative = round(cumulative + leg_km, 2)
        stops_out.append(
            {
                "stop_number": idx,
                "case_id": stop["case_id"],
                "case_reference": stop["case_reference"],
                "first_name": stop["first_name"],
                "city": stop["city"],
                "pin_code": stop["pin_code"],
                "risk_score": stop["risk_score"],
                "risk_band": stop["risk_band"],
                "status": stop["status"],
                "lat": stop["lat"],
                "lng": stop["lng"],
                "distance_from_prev_km": leg_km,
                "cumulative_km": cumulative,
            }
        )

    return {
        "agent_id": agent.id,
        "agent_name": agent.full_name,
        "username": agent.username,
        "generated_at": now_utc,
        "algorithm": "priority_nearest_neighbour_2opt",
        "distance_method": "haversine_straight_line",
        "disclaimer": ROUTE_DISCLAIMER,
        "start_point": start_point,
        "stops": stops_out,
        "location_unknown": location_unknown,
        "totals": {
            "stop_count": len(stops_out),
            "unknown_count": len(location_unknown),
            "truncated_count": truncated_count,
            "excluded_disputed": excluded_disputed,
            "excluded_future_promises": excluded_future_promises,
            "suggested_total_km": suggested_total_km,
            "current_order_total_km": current_order_total_km,
            "difference_km": round(suggested_total_km - current_order_total_km, 2),
        },
        "weights": {
            "max_stops": max_stops,
            "risk_weight": float(cfg["risk_weight"]),
            "distance_weight": float(cfg["distance_weight"]),
        },
        "visit_window_start": window_start,
        "visit_window_end": window_end,
        "timezone": tz.key,
        "outside_visit_window": outside_window,
        "visit_window_warning": visit_window_warning,
        "time_capped": time_capped,
    }


def get_manager_agent_route_plan(
    session: Session,
    *,
    manager: User,
    agent_id: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return an agent's suggested route plan inside manager scope (404 outside scope)."""
    visible_ids = get_visible_user_ids(session, manager)
    agent = (
        session.query(User)
        .filter(User.id == agent_id, User.role == UserRole.AGENT)
        .first()
    )
    if agent is None or agent.id not in visible_ids:
        raise RoutePlanError(404, "Agent not found.")

    plan = build_agent_route_plan(session, agent=agent, now=now)
    # Audit contains IDs and counts only — NEVER coordinates, names, or borrower PII.
    log_action(
        session,
        action="ROUTE_PLAN_VIEWED",
        entity_type="user",
        entity_id=str(agent.id),
        actor_id=manager.id,
        actor_role=manager.role.value,
        details={
            "agent_id": agent.id,
            "stop_count": plan["totals"]["stop_count"],
            "unknown_count": plan["totals"]["unknown_count"],
            "start_source": plan["start_point"]["source"],
            "outside_visit_window": plan["outside_visit_window"],
        },
    )
    session.commit()
    return plan
