"""Workload-balanced field allocation, reassignment, and routing config services (Module 4)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import utc_now
from app.core.security import get_visible_user_ids
from app.models.cases import Allocation, Case
from app.models.engagement import Payment
from app.models.enums import CaseChannel, CaseStatus, PaymentStatus, UserRole
from app.models.governance import ConfigSetting
from app.models.users import LoanAccount, User
from app.services.audit import log_action
from app.services.overrides import (
    effective_score_sql_expr,
    get_active_override_map,
    get_effective_score,
)
from app.services.routing import (
    get_dpd_bucket,
    get_dpd_buckets_spec,
    get_field_score_threshold,
    get_max_cases_per_agent,
    parse_dpd_buckets,
    route_case,
)

OPEN_CASE_STATUSES: tuple[CaseStatus, ...] = (
    CaseStatus.ASSIGNED,
    CaseStatus.IN_PROGRESS,
    CaseStatus.PROMISE_MADE,
    CaseStatus.DISPUTED,
)

REASON_NO_AGENT_FOR_PIN = "NO_AGENT_FOR_PIN"
REASON_AGENTS_AT_CAPACITY = "AGENTS_AT_CAPACITY"
REASON_READY_FOR_ALLOCATION = "READY_FOR_ALLOCATION"
NEUTRAL_PERFORMANCE_SCORE = 0.5


class AllocationError(ValueError):
    """Domain error carrying an HTTP status code for allocation and config endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _agent_covers_pin(agent: User, pin_code: str) -> bool:
    target = pin_code.strip()
    return any(str(pin).strip() == target for pin in (agent.pin_codes or []))


def _get_visible_active_agents(session: Session, visible_ids: set[int]) -> list[User]:
    if not visible_ids:
        return []
    return (
        session.query(User)
        .filter(
            User.role == UserRole.AGENT,
            User.is_active.is_(True),
            User.id.in_(visible_ids),
        )
        .order_by(User.id.asc())
        .all()
    )


def _get_open_workload_map(session: Session, agent_ids: list[int]) -> dict[int, int]:
    if not agent_ids:
        return {}
    rows = (
        session.query(Case.assigned_agent_id, func.count(Case.id))
        .filter(
            Case.assigned_agent_id.in_(agent_ids),
            Case.status.in_(OPEN_CASE_STATUSES),
        )
        .group_by(Case.assigned_agent_id)
        .all()
    )
    return {int(agent_id): int(count) for agent_id, count in rows if agent_id is not None}


def _get_performance_score_map(session: Session, agent_ids: list[int]) -> dict[int, float]:
    """Compute confirmed recovered / allocated amount per agent (0.5 when no history exists)."""
    scores = {agent_id: NEUTRAL_PERFORMANCE_SCORE for agent_id in agent_ids}
    if not agent_ids:
        return scores

    history_rows = (
        session.query(Allocation.agent_id, Allocation.case_id)
        .filter(Allocation.agent_id.in_(agent_ids))
        .distinct()
        .all()
    )
    if not history_rows:
        return scores

    cases_by_agent: dict[int, set[int]] = {}
    all_case_ids: set[int] = set()
    for agent_id, case_id in history_rows:
        cases_by_agent.setdefault(int(agent_id), set()).add(int(case_id))
        all_case_ids.add(int(case_id))

    overdue_rows = (
        session.query(Case.id, LoanAccount.overdue_amount)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .filter(Case.id.in_(all_case_ids))
        .all()
    )
    overdue_by_case = {int(cid): Decimal(str(amt)) for cid, amt in overdue_rows}

    recovered_rows = (
        session.query(Payment.case_id, func.sum(Payment.amount))
        .filter(
            Payment.case_id.in_(all_case_ids),
            Payment.status == PaymentStatus.CONFIRMED,
        )
        .group_by(Payment.case_id)
        .all()
    )
    recovered_by_case = {
        int(cid): Decimal(str(total or 0)) for cid, total in recovered_rows
    }

    for agent_id, case_ids in cases_by_agent.items():
        allocated_amount = sum(
            (overdue_by_case.get(cid, Decimal("0")) for cid in case_ids),
            Decimal("0"),
        )
        if allocated_amount <= 0:
            scores[agent_id] = NEUTRAL_PERFORMANCE_SCORE
            continue
        recovered_amount = sum(
            (recovered_by_case.get(cid, Decimal("0")) for cid in case_ids),
            Decimal("0"),
        )
        scores[agent_id] = float(recovered_amount / allocated_amount)

    return scores


def _select_best_agent(
    matching_agents: list[User],
    workload_map: dict[int, int],
    perf_map: dict[int, float],
    max_capacity: int,
) -> tuple[User | None, str | None]:
    if not matching_agents:
        return None, REASON_NO_AGENT_FOR_PIN

    eligible = [
        agent for agent in matching_agents if workload_map.get(agent.id, 0) < max_capacity
    ]
    if not eligible:
        return None, REASON_AGENTS_AT_CAPACITY

    # Tie-break order: lowest open workload, higher performance score, lowest user id.
    eligible.sort(
        key=lambda agent: (
            workload_map.get(agent.id, 0),
            -perf_map.get(agent.id, NEUTRAL_PERFORMANCE_SCORE),
            agent.id,
        )
    )
    return eligible[0], None


def run_routing_and_allocation(session: Session, *, actor: User) -> dict[str, Any]:
    """Route all NEW unrouted cases and allocate FIELD cases in risk_score DESC order."""
    threshold = get_field_score_threshold(session)
    max_capacity = get_max_cases_per_agent(session)
    buckets_spec = get_dpd_buckets_spec(session)

    now = utc_now()
    eff_expr = effective_score_sql_expr(now=now)
    unrouted_cases = (
        session.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(Case.status == CaseStatus.NEW, Case.channel.is_(None))
        .order_by(eff_expr.desc().nulls_last(), Case.id.asc())
        .all()
    )
    override_map = get_active_override_map(session, [c.id for c in unrouted_cases], now=now)

    visible_ids = get_visible_user_ids(session, actor)
    active_agents = _get_visible_active_agents(session, visible_ids)
    agent_ids = [agent.id for agent in active_agents]
    workload_map = _get_open_workload_map(session, agent_ids)
    perf_map = _get_performance_score_map(session, agent_ids)

    routed_field = 0
    routed_digital = 0
    allocated = 0
    unassigned: list[dict[str, Any]] = []

    for case in unrouted_cases:
        effective_score = get_effective_score(case, override_map.get(case.id))
        if effective_score is None:
            continue

        channel, _route_reason = route_case(
            session,
            case,
            actor=actor,
            threshold=threshold,
            effective_score=effective_score,
        )
        if channel == CaseChannel.DIGITAL:
            routed_digital += 1
            continue

        routed_field += 1
        pin_code = case.account.borrower.pin_code
        dpd_bucket = get_dpd_bucket(case.account.dpd, buckets_spec)
        matching_agents = [
            agent for agent in active_agents if _agent_covers_pin(agent, pin_code)
        ]
        chosen, fail_reason = _select_best_agent(
            matching_agents, workload_map, perf_map, max_capacity
        )

        if chosen is None:
            log_action(
                session,
                action="ALLOCATION_FAILED",
                entity_type="case",
                entity_id=str(case.id),
                actor_id=actor.id,
                actor_role=actor.role.value,
                details={
                    "reason": fail_reason,
                    "pin_code": pin_code,
                    "dpd_bucket": dpd_bucket,
                    "max_cases_per_agent": max_capacity,
                },
            )
            unassigned.append(
                {
                    "case_id": case.id,
                    "pin_code": pin_code,
                    "dpd_bucket": dpd_bucket,
                    "risk_score": effective_score,
                    "reason": fail_reason,
                }
            )
            continue

        workload_before = workload_map.get(chosen.id, 0)
        alloc_reason = (
            f"Pin {pin_code}, bucket {dpd_bucket}, {chosen.username} workload {workload_before}"
        )
        case.assigned_agent_id = chosen.id
        case.status = CaseStatus.ASSIGNED
        case.updated_at = utc_now()

        alloc_row = Allocation(
            case_id=case.id,
            agent_id=chosen.id,
            allocated_by=actor.id,
            reason=alloc_reason,
        )
        session.add(alloc_row)
        session.flush()

        log_action(
            session,
            action="CASE_ALLOCATED",
            entity_type="case",
            entity_id=str(case.id),
            actor_id=actor.id,
            actor_role=actor.role.value,
            details={
                "agent_id": chosen.id,
                "agent_username": chosen.username,
                "pin_code": pin_code,
                "dpd_bucket": dpd_bucket,
                "workload_before": workload_before,
                "performance_score": round(
                    perf_map.get(chosen.id, NEUTRAL_PERFORMANCE_SCORE), 4
                ),
                "reason": alloc_reason,
            },
        )
        workload_map[chosen.id] = workload_before + 1
        allocated += 1

    session.commit()
    return {
        "routed_field": routed_field,
        "routed_digital": routed_digital,
        "allocated": allocated,
        "unassigned": unassigned,
    }


def reassign_case(
    session: Session,
    *,
    case_id: int,
    target_agent_id: int,
    reason: str,
    actor: User,
) -> dict[str, Any]:
    """Reassign a case to an active, visible, under-capacity agent while keeping full history."""
    clean_reason = reason.strip()
    if not clean_reason:
        raise AllocationError(400, "Reassignment reason is required.")

    case = (
        session.query(Case)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise AllocationError(404, "Case not found.")
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise AllocationError(400, f"Cannot reassign a case with status {case.status.value}.")

    visible_ids = get_visible_user_ids(session, actor)
    if (
        actor.role != UserRole.EXECUTIVE
        and case.assigned_agent_id is not None
        and case.assigned_agent_id not in visible_ids
    ):
        raise AllocationError(403, "You are not authorized to reassign this case.")

    target = session.get(User, target_agent_id)
    if target is None:
        raise AllocationError(404, "Target agent not found.")
    if target.role != UserRole.AGENT:
        raise AllocationError(400, "Target user must have role AGENT.")
    if not target.is_active:
        raise AllocationError(400, "Target agent is inactive.")
    if target.id not in visible_ids:
        raise AllocationError(403, "Target agent is outside your visible team.")

    max_capacity = get_max_cases_per_agent(session)
    if target.id != case.assigned_agent_id:
        current_workload = _get_open_workload_map(session, [target.id]).get(target.id, 0)
        if current_workload >= max_capacity:
            raise AllocationError(
                409,
                f"Agent '{target.username}' is at max capacity ({max_capacity}).",
            )

    previous_agent_id = case.assigned_agent_id
    case.assigned_agent_id = target.id
    case.channel = CaseChannel.FIELD
    if case.status == CaseStatus.NEW:
        case.status = CaseStatus.ASSIGNED
    case.updated_at = utc_now()

    alloc_row = Allocation(
        case_id=case.id,
        agent_id=target.id,
        allocated_by=actor.id,
        reason=clean_reason,
    )
    session.add(alloc_row)
    session.flush()

    log_action(
        session,
        action="CASE_REASSIGNED",
        entity_type="case",
        entity_id=str(case.id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "previous_agent_id": previous_agent_id,
            "new_agent_id": target.id,
            "new_agent_username": target.username,
            "reason": clean_reason,
        },
    )
    session.commit()

    return {
        "case_id": case.id,
        "previous_agent_id": previous_agent_id,
        "agent_id": target.id,
        "agent_username": target.username,
        "status": case.status,
        "allocation_id": alloc_row.id,
        "reason": alloc_row.reason,
        "created_at": alloc_row.created_at,
    }


def get_workload_summary(session: Session, *, actor: User) -> dict[str, Any]:
    """Return per-agent open workload, capacity, pin codes, and DPD bucket counts."""
    visible_ids = get_visible_user_ids(session, actor)
    agents = _get_visible_active_agents(session, visible_ids)
    agent_ids = [agent.id for agent in agents]
    capacity = get_max_cases_per_agent(session)
    buckets_spec = get_dpd_buckets_spec(session)
    bucket_labels = parse_dpd_buckets(buckets_spec)
    perf_map = _get_performance_score_map(session, agent_ids)

    open_cases_by_agent: dict[int, list[int]] = {agent_id: [] for agent_id in agent_ids}
    if agent_ids:
        rows = (
            session.query(Case.assigned_agent_id, LoanAccount.dpd)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(
                Case.assigned_agent_id.in_(agent_ids),
                Case.status.in_(OPEN_CASE_STATUSES),
            )
            .all()
        )
        for assigned_id, dpd in rows:
            if assigned_id is not None:
                open_cases_by_agent[int(assigned_id)].append(int(dpd))

    items: list[dict[str, Any]] = []
    for agent in agents:
        dpds = open_cases_by_agent.get(agent.id, [])
        bucket_counts = {label: 0 for label in bucket_labels}
        for dpd in dpds:
            bucket = get_dpd_bucket(dpd, buckets_spec)
            bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1

        open_count = len(dpds)
        items.append(
            {
                "agent_id": agent.id,
                "username": agent.username,
                "full_name": agent.full_name,
                "open_cases": open_count,
                "capacity": capacity,
                "available": max(0, capacity - open_count),
                "utilization_pct": round((open_count / capacity) * 100, 1) if capacity else 0.0,
                "performance_score": round(
                    perf_map.get(agent.id, NEUTRAL_PERFORMANCE_SCORE), 4
                ),
                "pin_codes": list(agent.pin_codes or []),
                "dpd_buckets": bucket_counts,
            }
        )

    return {"max_cases_per_agent": capacity, "agents": items}


def get_unassigned_field_cases(session: Session, *, actor: User) -> list[dict[str, Any]]:
    """Return all unassigned FIELD cases along with the current live reason."""
    visible_ids = get_visible_user_ids(session, actor)
    active_agents = _get_visible_active_agents(session, visible_ids)
    agent_ids = [agent.id for agent in active_agents]
    workload_map = _get_open_workload_map(session, agent_ids)
    max_capacity = get_max_cases_per_agent(session)
    buckets_spec = get_dpd_buckets_spec(session)

    now = utc_now()
    eff_expr = effective_score_sql_expr(now=now)
    cases = (
        session.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(
            Case.channel == CaseChannel.FIELD,
            Case.assigned_agent_id.is_(None),
        )
        .order_by(eff_expr.desc().nulls_last(), Case.id.asc())
        .all()
    )
    override_map = get_active_override_map(session, [c.id for c in cases], now=now)

    items: list[dict[str, Any]] = []
    for case in cases:
        borrower = case.account.borrower
        matching = [agent for agent in active_agents if _agent_covers_pin(agent, borrower.pin_code)]
        if not matching:
            reason = REASON_NO_AGENT_FOR_PIN
        elif all(workload_map.get(agent.id, 0) >= max_capacity for agent in matching):
            reason = REASON_AGENTS_AT_CAPACITY
        else:
            reason = REASON_READY_FOR_ALLOCATION

        items.append(
            {
                "case_id": case.id,
                "status": case.status,
                "risk_score": get_effective_score(case, override_map.get(case.id)),
                "pin_code": borrower.pin_code,
                "city": borrower.city,
                "dpd": case.account.dpd,
                "dpd_bucket": get_dpd_bucket(case.account.dpd, buckets_spec),
                "overdue_amount": case.account.overdue_amount,
                "reason": reason,
            }
        )
    return items


def get_case_allocations(session: Session, *, case_id: int) -> list[dict[str, Any]]:
    """Return immutable chronological allocation history for one case."""
    rows = (
        session.query(Allocation)
        .options(
            joinedload(Allocation.agent),
            joinedload(Allocation.allocator),
        )
        .filter(Allocation.case_id == case_id)
        .order_by(Allocation.id.asc())
        .all()
    )
    return [
        {
            "id": row.id,
            "case_id": row.case_id,
            "agent_id": row.agent_id,
            "agent_username": row.agent.username if row.agent else None,
            "allocated_by": row.allocated_by,
            "allocated_by_username": row.allocator.username if row.allocator else None,
            "reason": row.reason,
            "created_at": row.created_at,
        }
        for row in rows
    ]


def get_routing_config(session: Session) -> dict[str, Any]:
    """Return the active routing threshold, agent capacity limit, and DPD buckets."""
    return {
        "field_score_threshold": get_field_score_threshold(session),
        "max_cases_per_agent": get_max_cases_per_agent(session),
        "dpd_buckets": get_dpd_buckets_spec(session),
    }


def _upsert_config_setting(
    session: Session,
    *,
    key: str,
    new_value: str,
    actor: User,
) -> None:
    row = session.query(ConfigSetting).filter(ConfigSetting.key == key).first()
    old_value = row.value if row is not None else None
    if row is None:
        session.add(ConfigSetting(key=key, value=new_value))
    else:
        row.value = new_value
    session.flush()

    log_action(
        session,
        action="CONFIG_CHANGED",
        entity_type="config_setting",
        entity_id=key,
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "key": key,
            "old_value": old_value,
            "new_value": new_value,
        },
    )


def update_routing_config(
    session: Session,
    *,
    field_score_threshold: int | None,
    max_cases_per_agent: int | None,
    actor: User,
) -> dict[str, Any]:
    """Update field_score_threshold and/or max_cases_per_agent with audit logging."""
    if field_score_threshold is None and max_cases_per_agent is None:
        raise AllocationError(400, "Provide at least one routing config field to update.")

    if field_score_threshold is not None:
        if not 0 <= field_score_threshold <= 100:
            raise AllocationError(400, "field_score_threshold must be between 0 and 100.")
        _upsert_config_setting(
            session,
            key="field_score_threshold",
            new_value=str(field_score_threshold),
            actor=actor,
        )

    if max_cases_per_agent is not None:
        if not 1 <= max_cases_per_agent <= 500:
            raise AllocationError(400, "max_cases_per_agent must be between 1 and 500.")
        _upsert_config_setting(
            session,
            key="max_cases_per_agent",
            new_value=str(max_cases_per_agent),
            actor=actor,
        )

    session.commit()
    return get_routing_config(session)


def list_team_agents(session: Session, *, actor: User) -> list[dict[str, Any]]:
    """Return agents in caller's visible team with workload and capacity (no contact details)."""
    visible_ids = get_visible_user_ids(session, actor)
    if not visible_ids:
        return []

    agents = (
        session.query(User)
        .filter(
            User.role == UserRole.AGENT,
            User.id.in_(visible_ids),
        )
        .order_by(User.id.asc())
        .all()
    )
    agent_ids = [agent.id for agent in agents]
    workload_map = _get_open_workload_map(session, agent_ids)
    capacity = get_max_cases_per_agent(session)

    return [
        {
            "id": agent.id,
            "username": agent.username,
            "full_name": agent.full_name,
            "pin_codes": list(agent.pin_codes or []),
            "is_active": bool(agent.is_active),
            "open_cases": workload_map.get(agent.id, 0),
            "capacity": capacity,
        }
        for agent in agents
    ]
