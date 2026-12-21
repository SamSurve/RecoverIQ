"""Real-data dashboard metrics, leaderboard, pin-code map coordinates, and agent progress."""

from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import utc_now
from app.core.security import apply_org_case_scope, get_visible_user_ids
from app.models.cases import Allocation, Case
from app.models.engagement import ContactAttempt, Dispute, Payment, Promise, Visit
from app.models.enums import (
    CaseChannel,
    CaseStatus,
    ContactChannel,
    ContactStatus,
    DisputeStatus,
    PaymentStatus,
    PromiseStatus,
    UserRole,
)
from app.models.governance import DEFAULT_CONFIG_SETTINGS, ConfigSetting
from app.models.users import Borrower, LoanAccount, User
from app.services.allocation import OPEN_CASE_STATUSES
from app.services.overrides import get_active_override_map, get_effective_score
from app.services.routing import get_dpd_bucket, get_dpd_buckets_spec, parse_dpd_buckets
from app.services.scoring import get_score_band

PINCODE_CSV_PATH = Path(__file__).resolve().parents[2] / "seed" / "pincode_coords.csv"
DEFAULT_TIMEZONE = "Asia/Kolkata"
_TWO_PLACES = Decimal("0.01")
_PIN_CACHE: dict[str, Any] = {"mtime": None, "coords": {}}

DIGITAL_CHANNELS: tuple[ContactChannel, ...] = (
    ContactChannel.WHATSAPP,
    ContactChannel.SMS,
    ContactChannel.EMAIL,
)


def _quantize(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(_TWO_PLACES)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _first_name(full_name: str | None) -> str:
    cleaned = (full_name or "").strip()
    return cleaned.split()[0] if cleaned else "Borrower"


def _get_timezone(session: Session) -> ZoneInfo:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == "timezone").first()
    tz_name = str(row[0]).strip() if row and row[0] else DEFAULT_TIMEZONE
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def _get_decimal_config(session: Session, key: str) -> Decimal:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == key).first()
    raw = str(row[0]).strip() if row and row[0] is not None else DEFAULT_CONFIG_SETTINGS[key]
    try:
        return _quantize(raw)
    except Exception:
        return _quantize(DEFAULT_CONFIG_SETTINGS[key])


def load_pincode_coords() -> dict[str, tuple[float, float]]:
    """Load illustrative pin-code centre coordinates (optional Redis cache for public data)."""
    from app.core.cache import get_public_json, set_public_json

    if not PINCODE_CSV_PATH.exists():
        return {}
    mtime = PINCODE_CSV_PATH.stat().st_mtime
    if _PIN_CACHE["mtime"] == mtime:
        return _PIN_CACHE["coords"]

    cache_key = f"pincode_coords:{int(mtime)}"
    cached = get_public_json(cache_key)
    if isinstance(cached, dict):
        parsed_cached: dict[str, tuple[float, float]] = {}
        for pin, pair in cached.items():
            if isinstance(pair, list) and len(pair) == 2:
                parsed_cached[str(pin)] = (float(pair[0]), float(pair[1]))
        _PIN_CACHE["mtime"] = mtime
        _PIN_CACHE["coords"] = parsed_cached
        return parsed_cached

    coords: dict[str, tuple[float, float]] = {}
    with PINCODE_CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            pin = (row.get("pin_code") or "").strip()
            if not pin:
                continue
            try:
                lat = float((row.get("lat") or "").strip())
                lng = float((row.get("lng") or "").strip())
            except ValueError:
                continue
            if -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
                coords[pin] = (lat, lng)

    set_public_json(cache_key, {pin: [lat, lng] for pin, (lat, lng) in coords.items()})
    _PIN_CACHE["mtime"] = mtime
    _PIN_CACHE["coords"] = coords
    return coords


def _scoped_case_query(
    session: Session,
    caller: User,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
    branch: str | None = None,
    region: str | None = None,
    portfolio_code: str | None = None,
):
    query = (
        session.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .join(Borrower, LoanAccount.borrower_id == Borrower.id)
    )
    if caller.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, caller)
        query = query.filter(
            or_(
                Case.assigned_agent_id.in_(visible_ids),
                Case.assigned_agent_id.is_(None),
            )
        )
        query = apply_org_case_scope(query, caller)

    if branch and branch.strip():
        query = query.filter(Case.branch == branch.strip())
    if region and region.strip():
        query = query.filter(Case.region == region.strip())
    if portfolio_code and portfolio_code.strip():
        query = query.filter(Case.portfolio_code == portfolio_code.strip())

    tz = _get_timezone(session)
    if from_date is not None:
        start_utc = datetime.combine(from_date, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
        query = query.filter(Case.created_at >= start_utc)
    if to_date is not None:
        end_utc = datetime.combine(to_date + timedelta(days=1), time(0, 0), tzinfo=tz).astimezone(
            timezone.utc
        )
        query = query.filter(Case.created_at < end_utc)
    return query, tz


def _confirmed_collected_by_case(session: Session, case_ids: list[int]) -> dict[int, Decimal]:
    if not case_ids:
        return {}
    rows = (
        session.query(Payment.case_id, func.coalesce(func.sum(Payment.amount), 0))
        .filter(
            Payment.case_id.in_(case_ids),
            Payment.status == PaymentStatus.CONFIRMED,
        )
        .group_by(Payment.case_id)
        .all()
    )
    return {int(cid): _quantize(total) for cid, total in rows}


def get_dashboard_summary(
    session: Session,
    *,
    caller: User,
    from_date: date | None = None,
    to_date: date | None = None,
    branch: str | None = None,
    region: str | None = None,
    portfolio_code: str | None = None,
) -> dict[str, Any]:
    """Compute real scoped KPIs: confirmed collected / intake overdue, status/channel/promise/dispute counts."""
    query, tz = _scoped_case_query(
        session,
        caller,
        from_date=from_date,
        to_date=to_date,
        branch=branch,
        region=region,
        portfolio_code=portfolio_code,
    )
    cases = query.options(joinedload(Case.account)).all()
    case_ids = [c.id for c in cases]

    total_overdue = sum(
        (_quantize(c.account.overdue_amount) for c in cases),
        Decimal("0.00"),
    )
    collected_map = _confirmed_collected_by_case(session, case_ids)
    total_collected = sum(collected_map.values(), Decimal("0.00"))

    if total_overdue > Decimal("0.00"):
        collection_rate: float | None = round(float((total_collected / total_overdue) * 100), 2)
        rate_note = None
    else:
        collection_rate = None
        rate_note = "No overdue balance in selected range."

    status_counts = {status.value: 0 for status in CaseStatus}
    channel_counts = {ch.value: 0 for ch in CaseChannel}
    channel_counts["UNROUTED"] = 0
    open_cases = 0

    for c in cases:
        status_counts[c.status.value] = status_counts.get(c.status.value, 0) + 1
        if c.status not in (CaseStatus.PAID, CaseStatus.CLOSED):
            open_cases += 1
        if c.channel is not None:
            channel_counts[c.channel.value] = channel_counts.get(c.channel.value, 0) + 1
        else:
            channel_counts["UNROUTED"] += 1

    open_promises = 0
    broken_promises = 0
    open_disputes = 0
    if case_ids:
        open_promises = (
            session.query(func.count(Promise.id))
            .filter(Promise.case_id.in_(case_ids), Promise.status == PromiseStatus.OPEN)
            .scalar()
            or 0
        )
        broken_promises = (
            session.query(func.count(Promise.id))
            .filter(Promise.case_id.in_(case_ids), Promise.status == PromiseStatus.BROKEN)
            .scalar()
            or 0
        )
        open_disputes = (
            session.query(func.count(Dispute.id))
            .filter(
                Dispute.case_id.in_(case_ids),
                Dispute.status.in_((DisputeStatus.OPEN, DisputeStatus.IN_REVIEW)),
            )
            .scalar()
            or 0
        )

    return {
        "from_date": from_date,
        "to_date": to_date,
        "timezone": tz.key,
        "total_cases": len(cases),
        "open_cases": open_cases,
        "total_overdue_amount": total_overdue,
        "confirmed_collected_amount": total_collected,
        "collection_rate": collection_rate,
        "collection_rate_formula": "SUM(payments.amount WHERE status=CONFIRMED) / SUM(loan_accounts.overdue_amount) * 100",
        "collection_rate_note": rate_note,
        "cases_by_status": status_counts,
        "cases_by_channel": channel_counts,
        "open_promises": int(open_promises),
        "broken_promises": int(broken_promises),
        "open_disputes": int(open_disputes),
    }


def get_dashboard_ageing(
    session: Session,
    *,
    caller: User,
    branch: str | None = None,
    region: str | None = None,
    portfolio_code: str | None = None,
) -> dict[str, Any]:
    """Return case count and overdue amount per configured DPD bucket."""
    query, _tz = _scoped_case_query(
        session,
        caller,
        branch=branch,
        region=region,
        portfolio_code=portfolio_code,
    )
    cases = query.options(joinedload(Case.account)).all()

    spec = get_dpd_buckets_spec(session)
    ordered_labels = parse_dpd_buckets(spec)
    counts: dict[str, int] = {label: 0 for label in ordered_labels}
    amounts: dict[str, Decimal] = {label: Decimal("0.00") for label in ordered_labels}

    total_overdue = Decimal("0.00")
    for c in cases:
        bucket = get_dpd_bucket(c.account.dpd, spec)
        if bucket not in counts:
            ordered_labels.append(bucket)
            counts[bucket] = 0
            amounts[bucket] = Decimal("0.00")
        amt = _quantize(c.account.overdue_amount)
        counts[bucket] += 1
        amounts[bucket] += amt
        total_overdue += amt

    return {
        "buckets_spec": spec,
        "total_cases": len(cases),
        "total_overdue_amount": total_overdue,
        "buckets": [
            {
                "bucket": label,
                "count": counts[label],
                "overdue_amount": _quantize(amounts[label]),
            }
            for label in ordered_labels
        ],
    }


def get_cost_per_recovery(session: Session, *, caller: User) -> dict[str, Any]:
    """Compute cost per confirmed rupee recovered using transparent configurable unit costs."""
    query, _tz = _scoped_case_query(session, caller)
    case_ids = [row[0] for row in query.with_entities(Case.id).all()]

    cost_visit = _get_decimal_config(session, "cost_per_visit")
    cost_nudge = _get_decimal_config(session, "cost_per_nudge")
    cost_call = _get_decimal_config(session, "cost_per_call")

    visits = 0
    nudges_sent = 0
    calls = 0
    collected = Decimal("0.00")

    if case_ids:
        visits = int(
            session.query(func.count(Visit.id)).filter(Visit.case_id.in_(case_ids)).scalar() or 0
        )
        nudges_sent = int(
            session.query(func.count(ContactAttempt.id))
            .filter(
                ContactAttempt.case_id.in_(case_ids),
                ContactAttempt.channel.in_(DIGITAL_CHANNELS),
                ContactAttempt.status == ContactStatus.SENT,
            )
            .scalar()
            or 0
        )
        calls = int(
            session.query(func.count(ContactAttempt.id))
            .filter(
                ContactAttempt.case_id.in_(case_ids),
                ContactAttempt.channel == ContactChannel.CALL,
                ContactAttempt.status == ContactStatus.SENT,
            )
            .scalar()
            or 0
        )
        collected = _quantize(
            session.query(func.coalesce(func.sum(Payment.amount), 0))
            .filter(
                Payment.case_id.in_(case_ids),
                Payment.status == PaymentStatus.CONFIRMED,
            )
            .scalar()
            or 0
        )

    visit_total = _quantize(Decimal(visits) * cost_visit)
    nudge_total = _quantize(Decimal(nudges_sent) * cost_nudge)
    call_total = _quantize(Decimal(calls) * cost_call)
    total_cost = _quantize(visit_total + nudge_total + call_total)

    if collected > Decimal("0.00"):
        cpr: Decimal | None = _quantize(total_cost / collected)
        reason = None
    else:
        cpr = None
        reason = "No confirmed payments collected yet; cannot divide cost by zero."

    return {
        "assumptions_label": "ILLUSTRATIVE ASSUMPTIONS",
        "formula": "(visits * cost_per_visit + nudges_sent * cost_per_nudge + calls * cost_per_call) / confirmed_collected",
        "visits": visits,
        "nudges_sent": nudges_sent,
        "calls": calls,
        "cost_per_visit": cost_visit,
        "cost_per_nudge": cost_nudge,
        "cost_per_call": cost_call,
        "visit_cost_total": visit_total,
        "nudge_cost_total": nudge_total,
        "call_cost_total": call_total,
        "total_cost": total_cost,
        "confirmed_collected": collected,
        "cost_per_recovery": cpr,
        "reason": reason,
    }


def _compute_agent_metrics(
    session: Session,
    agents: list[User],
) -> list[dict[str, Any]]:
    if not agents:
        return []
    agent_ids = [a.id for a in agents]

    open_cases_map = {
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

    visits_map = {
        int(aid): int(cnt)
        for aid, cnt in session.query(Visit.agent_id, func.count(Visit.id))
        .filter(Visit.agent_id.in_(agent_ids))
        .group_by(Visit.agent_id)
        .all()
    }

    calls_map = {
        int(aid): int(cnt)
        for aid, cnt in session.query(Case.assigned_agent_id, func.count(ContactAttempt.id))
        .join(ContactAttempt, ContactAttempt.case_id == Case.id)
        .filter(
            Case.assigned_agent_id.in_(agent_ids),
            ContactAttempt.channel == ContactChannel.CALL,
            ContactAttempt.status == ContactStatus.SENT,
        )
        .group_by(Case.assigned_agent_id)
        .all()
        if aid is not None
    }

    # Build distinct allocated/assigned case sets per agent for overdue & confirmed recovery.
    alloc_rows = (
        session.query(Allocation.agent_id, Allocation.case_id)
        .filter(Allocation.agent_id.in_(agent_ids))
        .distinct()
        .all()
    )
    assigned_rows = (
        session.query(Case.assigned_agent_id, Case.id)
        .filter(Case.assigned_agent_id.in_(agent_ids))
        .all()
    )
    cases_by_agent: dict[int, set[int]] = {aid: set() for aid in agent_ids}
    all_case_ids: set[int] = set()
    for aid, cid in alloc_rows:
        cases_by_agent[int(aid)].add(int(cid))
        all_case_ids.add(int(cid))
    for aid, cid in assigned_rows:
        if aid is not None:
            cases_by_agent[int(aid)].add(int(cid))
            all_case_ids.add(int(cid))

    overdue_by_case: dict[int, Decimal] = {}
    collected_by_case: dict[int, Decimal] = {}
    if all_case_ids:
        overdue_by_case = {
            int(cid): _quantize(amt)
            for cid, amt in session.query(Case.id, LoanAccount.overdue_amount)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(Case.id.in_(all_case_ids))
            .all()
        }
        collected_by_case = _confirmed_collected_by_case(session, list(all_case_ids))

    # Attribute confirmed collections to currently assigned agent (or sole allocated agent).
    collected_by_agent: dict[int, Decimal] = {aid: Decimal("0.00") for aid in agent_ids}
    if all_case_ids:
        current_assigned = dict(
            session.query(Case.id, Case.assigned_agent_id)
            .filter(Case.id.in_(all_case_ids))
            .all()
        )
        for cid, amt in collected_by_case.items():
            owner = current_assigned.get(cid)
            if owner is not None and int(owner) in collected_by_agent:
                collected_by_agent[int(owner)] += amt

    kept_map = {
        int(aid): int(cnt)
        for aid, cnt in session.query(Promise.created_by, func.count(Promise.id))
        .filter(
            Promise.created_by.in_(agent_ids),
            Promise.status == PromiseStatus.KEPT,
        )
        .group_by(Promise.created_by)
        .all()
    }
    broken_map = {
        int(aid): int(cnt)
        for aid, cnt in session.query(Promise.created_by, func.count(Promise.id))
        .filter(
            Promise.created_by.in_(agent_ids),
            Promise.status == PromiseStatus.BROKEN,
        )
        .group_by(Promise.created_by)
        .all()
    }

    items: list[dict[str, Any]] = []
    for agent in agents:
        case_ids = cases_by_agent[agent.id]
        allocated_overdue = sum(
            (overdue_by_case.get(cid, Decimal("0.00")) for cid in case_ids),
            Decimal("0.00"),
        )
        collected = _quantize(collected_by_agent[agent.id])
        ratio = (
            round(float(collected / allocated_overdue), 4)
            if allocated_overdue > Decimal("0.00")
            else 0.0
        )
        items.append(
            {
                "agent_id": agent.id,
                "username": agent.username,
                "full_name": agent.full_name,
                "is_active": bool(agent.is_active),
                "open_cases": open_cases_map.get(agent.id, 0),
                "visits": visits_map.get(agent.id, 0),
                "calls": calls_map.get(agent.id, 0),
                "confirmed_collected": collected,
                "allocated_overdue": _quantize(allocated_overdue),
                "promises_kept": kept_map.get(agent.id, 0),
                "promises_broken": broken_map.get(agent.id, 0),
                "recovery_ratio": ratio,
            }
        )
    return items


def get_agents_leaderboard(
    session: Session,
    *,
    caller: User,
    sort_by: str = "confirmed_collected",
    sort_dir: str = "desc",
) -> dict[str, Any]:
    """Return the REAL agent leaderboard scoped to caller's visible team (zeros for idle agents)."""
    visible_ids = get_visible_user_ids(session, caller)
    agents = (
        session.query(User)
        .filter(User.role == UserRole.AGENT, User.id.in_(visible_ids))
        .order_by(User.id.asc())
        .all()
        if visible_ids
        else []
    )
    items = _compute_agent_metrics(session, agents)

    allowed_keys = {
        "confirmed_collected",
        "open_cases",
        "visits",
        "calls",
        "promises_kept",
        "promises_broken",
        "recovery_ratio",
        "full_name",
    }
    key = sort_by if sort_by in allowed_keys else "confirmed_collected"
    reverse = sort_dir != "asc"
    items.sort(
        key=lambda row: (
            row[key].lower() if isinstance(row[key], str) else row[key],
            -row["agent_id"] if reverse else row["agent_id"],
        ),
        reverse=reverse,
    )

    return {
        "sort_by": key,
        "sort_dir": "desc" if reverse else "asc",
        "items": items,
        "total": len(items),
        "note": "Ranked by confirmed collections. Idle agents show zero.",
    }


def get_dashboard_activity(
    session: Session,
    *,
    caller: User,
    limit: int = 25,
) -> dict[str, Any]:
    """Return recent scoped events using borrower first name and masked case ref only."""
    safe_limit = max(1, min(100, int(limit)))
    query, _tz = _scoped_case_query(session, caller)
    case_rows = (
        query.options(joinedload(Case.account).joinedload(LoanAccount.borrower)).all()
    )
    if not case_rows:
        return {"items": [], "total": 0}

    case_ids = [c.id for c in case_rows]
    first_by_case = {c.id: _first_name(c.account.borrower.full_name) for c in case_rows}
    events: list[tuple[datetime, str, dict[str, Any]]] = []

    visits = (
        session.query(Visit)
        .options(joinedload(Visit.agent))
        .filter(Visit.case_id.in_(case_ids))
        .order_by(Visit.checkin_time.desc())
        .limit(safe_limit)
        .all()
    )
    for v in visits:
        ts = _as_utc(v.checkin_time)
        if ts is None:
            continue
        events.append(
            (
                ts,
                f"visit-{v.id}",
                {
                    "id": f"visit-{v.id}",
                    "event_type": "VISIT",
                    "timestamp": ts,
                    "case_id": v.case_id,
                    "case_reference": f"CASE-{v.case_id:04d}",
                    "borrower_first_name": first_by_case.get(v.case_id, "Borrower"),
                    "summary": f"Field visit check-in: {v.outcome}",
                    "actor": v.agent.username if v.agent else None,
                },
            )
        )

    payments = (
        session.query(Payment)
        .filter(
            Payment.case_id.in_(case_ids),
            Payment.status == PaymentStatus.CONFIRMED,
            Payment.confirmed_at.is_not(None),
        )
        .order_by(Payment.confirmed_at.desc())
        .limit(safe_limit)
        .all()
    )
    for p in payments:
        ts = _as_utc(p.confirmed_at)
        if ts is None:
            continue
        events.append(
            (
                ts,
                f"pay-{p.id}",
                {
                    "id": f"pay-{p.id}",
                    "event_type": "PAYMENT_CONFIRMED",
                    "timestamp": ts,
                    "case_id": p.case_id,
                    "case_reference": f"CASE-{p.case_id:04d}",
                    "borrower_first_name": first_by_case.get(p.case_id, "Borrower"),
                    "summary": f"Confirmed payment of Rs {_quantize(p.amount):,.2f}",
                    "actor": p.mode.value,
                },
            )
        )

    broken = (
        session.query(Promise)
        .options(joinedload(Promise.escalation_owner))
        .filter(
            Promise.case_id.in_(case_ids),
            Promise.status == PromiseStatus.BROKEN,
            Promise.resolved_at.is_not(None),
        )
        .order_by(Promise.resolved_at.desc())
        .limit(safe_limit)
        .all()
    )
    for pr in broken:
        ts = _as_utc(pr.resolved_at)
        if ts is None:
            continue
        events.append(
            (
                ts,
                f"broken-{pr.id}",
                {
                    "id": f"broken-{pr.id}",
                    "event_type": "PROMISE_BROKEN",
                    "timestamp": ts,
                    "case_id": pr.case_id,
                    "case_reference": f"CASE-{pr.case_id:04d}",
                    "borrower_first_name": first_by_case.get(pr.case_id, "Borrower"),
                    "summary": f"Promise broken (Rs {_quantize(pr.promised_amount):,.2f} due {pr.promised_date.isoformat()})",
                    "actor": pr.escalation_owner.username if pr.escalation_owner else None,
                },
            )
        )
        if pr.escalated_to is not None:
            esc_owner = pr.escalation_owner.username if pr.escalation_owner else "manager"
            events.append(
                (
                    ts,
                    f"esc-{pr.id}",
                    {
                        "id": f"esc-{pr.id}",
                        "event_type": "ESCALATION",
                        "timestamp": ts,
                        "case_id": pr.case_id,
                        "case_reference": f"CASE-{pr.case_id:04d}",
                        "borrower_first_name": first_by_case.get(pr.case_id, "Borrower"),
                        "summary": f"Case escalated to {esc_owner}",
                        "actor": esc_owner,
                    },
                )
            )

    disputes = (
        session.query(Dispute)
        .options(joinedload(Dispute.creator))
        .filter(Dispute.case_id.in_(case_ids))
        .order_by(Dispute.id.desc())
        .limit(safe_limit)
        .all()
    )
    for d in disputes:
        ts = _as_utc(d.created_at)
        if ts is None:
            continue
        events.append(
            (
                ts,
                f"disp-{d.id}",
                {
                    "id": f"disp-{d.id}",
                    "event_type": "DISPUTE_RAISED",
                    "timestamp": ts,
                    "case_id": d.case_id,
                    "case_reference": f"CASE-{d.case_id:04d}",
                    "borrower_first_name": first_by_case.get(d.case_id, "Borrower"),
                    "summary": f"Dispute raised ({d.reason_code or 'OTHER'})",
                    "actor": d.creator.username if d.creator else None,
                },
            )
        )

    events.sort(key=lambda item: (item[0], item[1]), reverse=True)
    trimmed = [item[2] for item in events[:safe_limit]]
    return {"items": trimmed, "total": len(trimmed)}


def get_map_cases(session: Session, *, caller: User) -> dict[str, Any]:
    """Return scoped cases mapped to approximate pin-code centres (no external geocoding)."""
    coords_map = load_pincode_coords()
    query, _tz = _scoped_case_query(session, caller)
    cases = query.options(joinedload(Case.account).joinedload(LoanAccount.borrower)).all()
    override_map = get_active_override_map(session, [c.id for c in cases])

    items: list[dict[str, Any]] = []
    unmapped = 0
    for c in cases:
        b = c.account.borrower
        pin = (b.pin_code or "").strip()
        point = coords_map.get(pin)
        if point is None:
            unmapped += 1
            continue
        effective_score = get_effective_score(c, override_map.get(c.id))
        items.append(
            {
                "case_id": c.id,
                "case_reference": f"CASE-{c.id:04d}",
                "borrower_first_name": _first_name(b.full_name),
                "city": b.city,
                "state": b.state,
                "pin_code": pin,
                "lat": point[0],
                "lng": point[1],
                "risk_score": effective_score,
                "risk_band": get_score_band(effective_score) if effective_score is not None else None,
                "status": c.status.value,
                "channel": c.channel.value if c.channel is not None else None,
                "overdue_amount": _quantize(c.account.overdue_amount),
                "is_approximate": True,
            }
        )

    return {
        "items": items,
        "total": len(items),
        "unmapped_count": unmapped,
        "coord_source_note": "ILLUSTRATIVE approximate pin-code centres from backend/seed/pincode_coords.csv (no street-level geocoding).",
    }


def get_portfolio_breakdown(session: Session, *, caller: User) -> dict[str, Any]:
    """Aggregate totals by city and by L2 manager team (L1_MANAGER and EXECUTIVE)."""
    query, _tz = _scoped_case_query(session, caller)
    cases = query.options(joinedload(Case.account).joinedload(LoanAccount.borrower)).all()
    case_ids = [c.id for c in cases]
    collected_map = _confirmed_collected_by_case(session, case_ids)

    city_buckets: dict[str, dict[str, Any]] = {}
    for c in cases:
        city = (c.account.borrower.city or "Unknown").strip() or "Unknown"
        bucket = city_buckets.setdefault(
            city,
            {
                "label": city,
                "case_count": 0,
                "open_cases": 0,
                "overdue_amount": Decimal("0.00"),
                "confirmed_collected": Decimal("0.00"),
                "agent_count": None,
            },
        )
        bucket["case_count"] += 1
        if c.status not in (CaseStatus.PAID, CaseStatus.CLOSED):
            bucket["open_cases"] += 1
        bucket["overdue_amount"] += _quantize(c.account.overdue_amount)
        bucket["confirmed_collected"] += collected_map.get(c.id, Decimal("0.00"))

    by_city: list[dict[str, Any]] = []
    for bucket in city_buckets.values():
        overdue = _quantize(bucket["overdue_amount"])
        collected = _quantize(bucket["confirmed_collected"])
        rate = round(float((collected / overdue) * 100), 2) if overdue > Decimal("0.00") else None
        by_city.append(
            {
                "label": bucket["label"],
                "case_count": bucket["case_count"],
                "open_cases": bucket["open_cases"],
                "overdue_amount": overdue,
                "confirmed_collected": collected,
                "collection_rate": rate,
                "agent_count": None,
            }
        )
    by_city.sort(key=lambda r: r["overdue_amount"], reverse=True)

    # Build L2 team slices inside caller visibility.
    visible_ids = get_visible_user_ids(session, caller)
    l2_managers = (
        session.query(User)
        .filter(User.role == UserRole.L2_MANAGER, User.id.in_(visible_ids))
        .order_by(User.full_name.asc(), User.id.asc())
        .all()
        if visible_ids
        else []
    )

    by_team: list[dict[str, Any]] = []
    covered_agent_ids: set[int] = set()
    for l2 in l2_managers:
        team_ids = get_visible_user_ids(session, l2)
        team_agents = (
            session.query(User.id)
            .filter(User.role == UserRole.AGENT, User.id.in_(team_ids))
            .all()
        )
        agent_id_set = {int(row[0]) for row in team_agents}
        covered_agent_ids.update(agent_id_set)

        team_cases = [c for c in cases if c.assigned_agent_id in agent_id_set]
        overdue = sum(
            (_quantize(c.account.overdue_amount) for c in team_cases),
            Decimal("0.00"),
        )
        collected = sum(
            (collected_map.get(c.id, Decimal("0.00")) for c in team_cases),
            Decimal("0.00"),
        )
        open_cnt = sum(1 for c in team_cases if c.status not in (CaseStatus.PAID, CaseStatus.CLOSED))
        rate = round(float((collected / overdue) * 100), 2) if overdue > Decimal("0.00") else None
        by_team.append(
            {
                "label": l2.full_name,
                "case_count": len(team_cases),
                "open_cases": open_cnt,
                "overdue_amount": _quantize(overdue),
                "confirmed_collected": _quantize(collected),
                "collection_rate": rate,
                "agent_count": len(agent_id_set),
            }
        )

    direct_cases = [
        c for c in cases if c.assigned_agent_id is None or c.assigned_agent_id not in covered_agent_ids
    ]
    if direct_cases:
        overdue = sum(
            (_quantize(c.account.overdue_amount) for c in direct_cases),
            Decimal("0.00"),
        )
        collected = sum(
            (collected_map.get(c.id, Decimal("0.00")) for c in direct_cases),
            Decimal("0.00"),
        )
        open_cnt = sum(
            1 for c in direct_cases if c.status not in (CaseStatus.PAID, CaseStatus.CLOSED)
        )
        rate = round(float((collected / overdue) * 100), 2) if overdue > Decimal("0.00") else None
        by_team.append(
            {
                "label": "Digital / Unassigned pool",
                "case_count": len(direct_cases),
                "open_cases": open_cnt,
                "overdue_amount": _quantize(overdue),
                "confirmed_collected": _quantize(collected),
                "collection_rate": rate,
                "agent_count": 0,
            }
        )

    return {"by_city": by_city, "by_team": by_team}


def get_agent_progress(session: Session, *, agent: User) -> dict[str, Any]:
    """Return an agent's own activity, confirmed collections, and rank/total only."""
    tz = _get_timezone(session)
    now_local = utc_now().astimezone(tz)
    today_local = now_local.date()
    week_start_local = today_local - timedelta(days=today_local.weekday())

    today_start_utc = datetime.combine(today_local, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
    week_start_utc = datetime.combine(week_start_local, time(0, 0), tzinfo=tz).astimezone(
        timezone.utc
    )

    open_cases = int(
        session.query(func.count(Case.id))
        .filter(Case.assigned_agent_id == agent.id, Case.status.in_(OPEN_CASE_STATUSES))
        .scalar()
        or 0
    )
    visits_today = int(
        session.query(func.count(Visit.id))
        .filter(Visit.agent_id == agent.id, Visit.checkin_time >= today_start_utc)
        .scalar()
        or 0
    )
    visits_week = int(
        session.query(func.count(Visit.id))
        .filter(Visit.agent_id == agent.id, Visit.checkin_time >= week_start_utc)
        .scalar()
        or 0
    )
    calls_today = int(
        session.query(func.count(ContactAttempt.id))
        .join(Case, ContactAttempt.case_id == Case.id)
        .filter(
            Case.assigned_agent_id == agent.id,
            ContactAttempt.channel == ContactChannel.CALL,
            ContactAttempt.status == ContactStatus.SENT,
            ContactAttempt.sent_at >= today_start_utc,
        )
        .scalar()
        or 0
    )
    calls_week = int(
        session.query(func.count(ContactAttempt.id))
        .join(Case, ContactAttempt.case_id == Case.id)
        .filter(
            Case.assigned_agent_id == agent.id,
            ContactAttempt.channel == ContactChannel.CALL,
            ContactAttempt.status == ContactStatus.SENT,
            ContactAttempt.sent_at >= week_start_utc,
        )
        .scalar()
        or 0
    )

    collected_week = _quantize(
        session.query(func.coalesce(func.sum(Payment.amount), 0))
        .join(Case, Payment.case_id == Case.id)
        .filter(
            Case.assigned_agent_id == agent.id,
            Payment.status == PaymentStatus.CONFIRMED,
            Payment.confirmed_at >= week_start_utc,
        )
        .scalar()
        or 0
    )
    collected_total = _quantize(
        session.query(func.coalesce(func.sum(Payment.amount), 0))
        .join(Case, Payment.case_id == Case.id)
        .filter(
            Case.assigned_agent_id == agent.id,
            Payment.status == PaymentStatus.CONFIRMED,
        )
        .scalar()
        or 0
    )
    promises_kept = int(
        session.query(func.count(Promise.id))
        .filter(Promise.created_by == agent.id, Promise.status == PromiseStatus.KEPT)
        .scalar()
        or 0
    )
    promises_broken = int(
        session.query(func.count(Promise.id))
        .filter(Promise.created_by == agent.id, Promise.status == PromiseStatus.BROKEN)
        .scalar()
        or 0
    )

    # Real rank against active AGENT users by total confirmed collections (rank + total only).
    active_agents = (
        session.query(User)
        .filter(User.role == UserRole.AGENT, User.is_active.is_(True))
        .order_by(User.id.asc())
        .all()
    )
    metrics = _compute_agent_metrics(session, active_agents)
    metrics.sort(key=lambda r: (-r["confirmed_collected"], r["agent_id"]))
    total_agents = len(metrics)

    has_activity = (
        collected_total > Decimal("0.00")
        or visits_week > 0
        or calls_week > 0
        or promises_kept > 0
        or promises_broken > 0
    )
    rank: int | None = None
    if has_activity:
        for idx, row in enumerate(metrics, start=1):
            if row["agent_id"] == agent.id:
                rank = idx
                break

    rank_label = f"#{rank} of {total_agents}" if rank is not None else "No ranking yet"

    return {
        "open_cases": open_cases,
        "visits_today": visits_today,
        "calls_today": calls_today,
        "visits_this_week": visits_week,
        "calls_this_week": calls_week,
        "confirmed_collected_this_week": collected_week,
        "confirmed_collected_total": collected_total,
        "promises_kept": promises_kept,
        "promises_broken": promises_broken,
        "rank": rank,
        "total_agents": total_agents,
        "rank_label": rank_label,
        "week_start_date": week_start_local,
    }
