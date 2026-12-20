"""Services for Module 5 agent visits, call logs, case timeline, and summary counts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.database import utc_now
from app.models.cases import Allocation, Case, RiskScore
from app.models.engagement import ContactAttempt, Dispute, Promise, Visit
from app.models.enums import CaseStatus, ContactChannel, ContactStatus, PromiseStatus
from app.models.users import User
from app.services.allocation import OPEN_CASE_STATUSES
from app.services.audit import log_action
from app.services.overrides import get_active_override_map, get_effective_score
from app.services.scoring import get_score_band
from app.utils.offline import (
    find_existing_by_client_action_id,
    is_recorded_offline,
    normalize_client_action_id,
    normalize_utc,
)

HIGH_RISK_MIN_SCORE = 60

# Stable secondary ordering when events share the same timestamp tick (e.g., SQLite fast tests).
TIMELINE_EVENT_PRIORITY: dict[str, int] = {
    "SCORE": 10,
    "ALLOCATION": 20,
    "VISIT": 30,
    "CALL": 40,
    "PROMISE": 50,
    "DISPUTE": 60,
}


class AgentActionError(ValueError):
    """Domain error carrying an HTTP status code for agent visit and call routes."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _get_owned_case(session: Session, *, case_id: int, agent: User) -> Case:
    case = session.get(Case, case_id)
    if case is None:
        raise AgentActionError(404, "Case not found.")
    if case.assigned_agent_id != agent.id:
        raise AgentActionError(403, "You can only log actions for cases assigned to you.")
    return case


def _split_call_message(message: str | None) -> tuple[str, str | None]:
    if not message:
        return "Call logged", None
    parts = message.split("\n", 1)
    outcome = parts[0].strip() or "Call logged"
    notes = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
    return outcome, notes


def _serialize_visit(visit: Visit, case: Case, *, duplicate: bool = False) -> dict[str, Any]:
    return {
        "id": visit.id,
        "case_id": visit.case_id,
        "agent_id": visit.agent_id,
        "checkin_time": visit.checkin_time,
        "latitude": visit.latitude,
        "longitude": visit.longitude,
        "outcome": visit.outcome,
        "notes": visit.notes,
        "case_status": case.status,
        "client_action_id": visit.client_action_id,
        "captured_at": visit.captured_at,
        "recorded_offline": is_recorded_offline(visit.captured_at, visit.checkin_time),
        "duplicate": duplicate,
    }


def _serialize_call(attempt: ContactAttempt, *, duplicate: bool = False) -> dict[str, Any]:
    outcome, notes = _split_call_message(attempt.message)
    return {
        "id": attempt.id,
        "case_id": attempt.case_id,
        "channel": attempt.channel.value,
        "status": attempt.status.value,
        "outcome": outcome,
        "notes": notes,
        "sent_at": attempt.sent_at,
        "client_action_id": attempt.client_action_id,
        "captured_at": attempt.captured_at,
        "recorded_offline": is_recorded_offline(attempt.captured_at, attempt.sent_at),
        "duplicate": duplicate,
    }


def record_visit(
    session: Session,
    *,
    case_id: int,
    agent: User,
    latitude: float,
    longitude: float,
    outcome: str,
    notes: str | None,
    client_action_id: str | None = None,
    captured_at: datetime | None = None,
) -> dict[str, Any]:
    """Record a GPS-stamped field visit and move ASSIGNED -> IN_PROGRESS on first visit."""
    case = _get_owned_case(session, case_id=case_id, agent=agent)
    try:
        action_id = normalize_client_action_id(client_action_id)
    except ValueError as exc:
        raise AgentActionError(400, str(exc)) from exc
    captured_utc = normalize_utc(captured_at)

    if action_id:
        existing = find_existing_by_client_action_id(session, Visit, action_id)
        if existing is not None:
            if existing.case_id == case.id and existing.agent_id == agent.id:
                return _serialize_visit(existing, case, duplicate=True)
            raise AgentActionError(409, "This client_action_id is already used by another record.")

    now = utc_now()
    recorded_offline = is_recorded_offline(captured_utc, now)
    status_before = case.status

    visit = Visit(
        case_id=case.id,
        agent_id=agent.id,
        checkin_time=now,
        latitude=latitude,
        longitude=longitude,
        outcome=outcome,
        notes=notes,
        client_action_id=action_id,
        captured_at=captured_utc,
    )
    session.add(visit)

    if case.status == CaseStatus.ASSIGNED:
        case.status = CaseStatus.IN_PROGRESS
        case.updated_at = now

    try:
        session.flush()
        log_action(
            session,
            action="VISIT_CHECKIN",
            entity_type="case",
            entity_id=str(case.id),
            actor_id=agent.id,
            actor_role=agent.role.value,
            details={
                "visit_id": visit.id,
                "outcome": outcome,
                "has_gps": True,
                "status_before": status_before.value,
                "status_after": case.status.value,
                "recorded_offline": recorded_offline,
            },
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if action_id:
            existing = find_existing_by_client_action_id(session, Visit, action_id)
            if existing is not None:
                if existing.case_id == case.id and existing.agent_id == agent.id:
                    fresh_case = session.get(Case, case_id) or case
                    return _serialize_visit(existing, fresh_case, duplicate=True)
                raise AgentActionError(
                    409, "This client_action_id is already used by another record."
                ) from exc
        raise

    return _serialize_visit(visit, case, duplicate=False)


def record_call(
    session: Session,
    *,
    case_id: int,
    agent: User,
    outcome: str,
    notes: str | None,
    client_action_id: str | None = None,
    captured_at: datetime | None = None,
) -> dict[str, Any]:
    """Record a borrower call attempt in contact_attempts and append CALL_LOGGED audit."""
    case = _get_owned_case(session, case_id=case_id, agent=agent)
    try:
        action_id = normalize_client_action_id(client_action_id)
    except ValueError as exc:
        raise AgentActionError(400, str(exc)) from exc
    captured_utc = normalize_utc(captured_at)

    if action_id:
        existing = find_existing_by_client_action_id(session, ContactAttempt, action_id)
        if existing is not None:
            if existing.case_id == case.id and existing.channel == ContactChannel.CALL:
                return _serialize_call(existing, duplicate=True)
            raise AgentActionError(409, "This client_action_id is already used by another record.")

    now = utc_now()
    recorded_offline = is_recorded_offline(captured_utc, now)
    message = f"{outcome}\n{notes}" if notes else outcome

    attempt = ContactAttempt(
        case_id=case.id,
        channel=ContactChannel.CALL,
        status=ContactStatus.SENT,
        message=message,
        sent_at=now,
        client_action_id=action_id,
        captured_at=captured_utc,
    )
    session.add(attempt)

    try:
        session.flush()
        log_action(
            session,
            action="CALL_LOGGED",
            entity_type="case",
            entity_id=str(case.id),
            actor_id=agent.id,
            actor_role=agent.role.value,
            details={
                "contact_id": attempt.id,
                "channel": ContactChannel.CALL.value,
                "outcome": outcome,
                "recorded_offline": recorded_offline,
            },
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if action_id:
            existing = find_existing_by_client_action_id(session, ContactAttempt, action_id)
            if existing is not None:
                if existing.case_id == case.id and existing.channel == ContactChannel.CALL:
                    return _serialize_call(existing, duplicate=True)
                raise AgentActionError(
                    409, "This client_action_id is already used by another record."
                ) from exc
        raise

    return _serialize_call(attempt, duplicate=False)


def get_case_timeline(session: Session, *, case_id: int) -> list[dict[str, Any]]:
    """Return allocations, visits, calls, and risk scores merged in chronological order."""
    events: list[tuple[datetime, str, int, dict[str, Any]]] = []

    scores = (
        session.query(RiskScore)
        .filter(RiskScore.case_id == case_id)
        .all()
    )
    for row in scores:
        reasons_text = "; ".join(row.reasons) if row.reasons else "No reasons recorded."
        events.append(
            (
                row.created_at,
                "SCORE",
                row.id,
                {
                    "id": f"score-{row.id}",
                    "event_type": "SCORE",
                    "timestamp": row.created_at,
                    "title": f"Risk scored {row.score} ({get_score_band(row.score)})",
                    "detail": reasons_text,
                    "actor": row.model_version,
                    "latitude": None,
                    "longitude": None,
                    "meta": {"score": row.score, "band": get_score_band(row.score)},
                },
            )
        )

    allocations = (
        session.query(Allocation)
        .options(joinedload(Allocation.agent), joinedload(Allocation.allocator))
        .filter(Allocation.case_id == case_id)
        .all()
    )
    for row in allocations:
        agent_name = row.agent.username if row.agent else f"agent #{row.agent_id}"
        actor_name = row.allocator.username if row.allocator else None
        events.append(
            (
                row.created_at,
                "ALLOCATION",
                row.id,
                {
                    "id": f"allocation-{row.id}",
                    "event_type": "ALLOCATION",
                    "timestamp": row.created_at,
                    "title": f"Assigned to {agent_name}",
                    "detail": row.reason,
                    "actor": actor_name,
                    "latitude": None,
                    "longitude": None,
                    "meta": {"agent_id": row.agent_id},
                },
            )
        )

    visits = (
        session.query(Visit)
        .options(joinedload(Visit.agent))
        .filter(Visit.case_id == case_id)
        .all()
    )
    for row in visits:
        detail = f"{row.outcome} - {row.notes}" if row.notes else row.outcome
        events.append(
            (
                row.checkin_time,
                "VISIT",
                row.id,
                {
                    "id": f"visit-{row.id}",
                    "event_type": "VISIT",
                    "timestamp": row.checkin_time,
                    "title": "Field check-in",
                    "detail": detail,
                    "actor": row.agent.username if row.agent else None,
                    "latitude": row.latitude,
                    "longitude": row.longitude,
                    "meta": {
                        "outcome": row.outcome,
                        "captured_at": row.captured_at.isoformat() if row.captured_at else None,
                        "recorded_offline": is_recorded_offline(row.captured_at, row.checkin_time),
                    },
                },
            )
        )

    calls = (
        session.query(ContactAttempt)
        .filter(
            ContactAttempt.case_id == case_id,
            ContactAttempt.channel == ContactChannel.CALL,
        )
        .all()
    )
    for row in calls:
        outcome, notes = _split_call_message(row.message)
        detail = f"{outcome} - {notes}" if notes else outcome
        events.append(
            (
                row.sent_at,
                "CALL",
                row.id,
                {
                    "id": f"call-{row.id}",
                    "event_type": "CALL",
                    "timestamp": row.sent_at,
                    "title": "Call logged",
                    "detail": detail,
                    "actor": None,
                    "latitude": None,
                    "longitude": None,
                    "meta": {
                        "outcome": outcome,
                        "status": row.status.value,
                        "captured_at": row.captured_at.isoformat() if row.captured_at else None,
                        "recorded_offline": is_recorded_offline(row.captured_at, row.sent_at),
                    },
                },
            )
        )

    promises = (
        session.query(Promise)
        .options(joinedload(Promise.creator), joinedload(Promise.escalation_owner))
        .filter(Promise.case_id == case_id)
        .all()
    )
    for row in promises:
        created_ts = row.created_at or utc_now()
        amt_text = f"Rs {float(row.promised_amount):,.2f}"
        detail = f"Promised {amt_text} by {row.promised_date.isoformat()}"
        if row.note:
            detail = f"{detail} - {row.note}"
        events.append(
            (
                created_ts,
                "PROMISE",
                row.id * 10,
                {
                    "id": f"promise-{row.id}-created",
                    "event_type": "PROMISE",
                    "timestamp": created_ts,
                    "title": "Promise recorded",
                    "detail": detail,
                    "actor": row.creator.username if row.creator else None,
                    "latitude": None,
                    "longitude": None,
                    "meta": {
                        "promise_id": row.id,
                        "status": row.status.value,
                        "promised_date": row.promised_date.isoformat(),
                        "captured_at": row.captured_at.isoformat() if row.captured_at else None,
                        "recorded_offline": is_recorded_offline(row.captured_at, created_ts),
                    },
                },
            )
        )
        if row.resolved_at is not None:
            if row.status == PromiseStatus.KEPT:
                title = "Promise kept"
                res_detail = f"Confirmed payments covered {amt_text} within the grace period."
            elif row.status == PromiseStatus.BROKEN:
                owner_name = row.escalation_owner.username if row.escalation_owner else "manager"
                title = "Promise broken & escalated"
                res_detail = (
                    f"Promised {amt_text} due {row.promised_date.isoformat()} missed grace period. "
                    f"Escalated to {owner_name}."
                )
            elif row.status == PromiseStatus.CANCELLED:
                title = "Promise cancelled"
                res_detail = f"Reason: {row.cancel_reason}" if row.cancel_reason else "Promise cancelled."
            else:
                continue
            events.append(
                (
                    row.resolved_at,
                    "PROMISE",
                    row.id * 10 + 1,
                    {
                        "id": f"promise-{row.id}-{row.status.value.lower()}",
                        "event_type": "PROMISE",
                        "timestamp": row.resolved_at,
                        "title": title,
                        "detail": res_detail,
                        "actor": row.escalation_owner.username if row.escalation_owner else None,
                        "latitude": None,
                        "longitude": None,
                        "meta": {"promise_id": row.id, "status": row.status.value},
                    },
                )
            )

    disputes = (
        session.query(Dispute)
        .options(
            joinedload(Dispute.creator),
            joinedload(Dispute.owner),
            joinedload(Dispute.resolver),
        )
        .filter(Dispute.case_id == case_id)
        .all()
    )
    for row in disputes:
        created_ts = row.created_at or utc_now()
        code_label = row.reason_code or "OTHER"
        events.append(
            (
                created_ts,
                "DISPUTE",
                row.id * 10,
                {
                    "id": f"dispute-{row.id}-raised",
                    "event_type": "DISPUTE",
                    "timestamp": created_ts,
                    "title": f"Dispute raised ({code_label})",
                    "detail": row.reason,
                    "actor": row.creator.username if row.creator else None,
                    "latitude": None,
                    "longitude": None,
                    "meta": {
                        "dispute_id": row.id,
                        "reason_code": code_label,
                        "status": row.status.value,
                    },
                },
            )
        )
        if row.resolved_at is not None:
            outcome_label = row.resolution_outcome or row.status.value
            res_detail = row.resolution_note or "Resolved by manager."
            events.append(
                (
                    row.resolved_at,
                    "DISPUTE",
                    row.id * 10 + 1,
                    {
                        "id": f"dispute-{row.id}-resolved",
                        "event_type": "DISPUTE",
                        "timestamp": row.resolved_at,
                        "title": f"Dispute resolved ({outcome_label})",
                        "detail": res_detail,
                        "actor": row.resolver.username if row.resolver else None,
                        "latitude": None,
                        "longitude": None,
                        "meta": {
                            "dispute_id": row.id,
                            "outcome": outcome_label,
                            "status": row.status.value,
                        },
                    },
                )
            )

    events.sort(key=lambda item: (item[0], TIMELINE_EVENT_PRIORITY.get(item[1], 99), item[2]))
    return [item[3] for item in events]


def get_agent_summary(session: Session, *, agent: User) -> dict[str, int]:
    """Return open cases, high-risk open count, visits today, and calls today (UTC)."""
    open_cases = (
        session.query(Case)
        .filter(
            Case.assigned_agent_id == agent.id,
            Case.status.in_(OPEN_CASE_STATUSES),
        )
        .all()
    )
    open_count = len(open_cases)
    override_map = get_active_override_map(session, [c.id for c in open_cases])
    high_risk_count = sum(
        1
        for case in open_cases
        if (get_effective_score(case, override_map.get(case.id)) or 0) >= HIGH_RISK_MIN_SCORE
    )

    today_start = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    visits_today = (
        session.query(Visit)
        .filter(
            Visit.agent_id == agent.id,
            Visit.checkin_time >= today_start,
        )
        .count()
    )
    calls_today = (
        session.query(ContactAttempt)
        .join(Case, ContactAttempt.case_id == Case.id)
        .filter(
            Case.assigned_agent_id == agent.id,
            ContactAttempt.channel == ContactChannel.CALL,
            ContactAttempt.sent_at >= today_start,
        )
        .count()
    )

    return {
        "open_cases": open_count,
        "high_risk_count": high_risk_count,
        "visits_today": visits_today,
        "calls_today": calls_today,
    }
