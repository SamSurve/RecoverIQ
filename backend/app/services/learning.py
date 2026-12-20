"""Transparent outcome analytics, rule-weight tuning suggestions, rescoring, and next-best actions.

Invariants:
- Suggestions ONLY suggest. Nothing changes scoring weights, routes, or allocations without
  explicit approval from an L1_MANAGER or EXECUTIVE.
- No black-box model or ML accuracy claims: this module performs rule-weight tuning from outcomes.
- No personal data (names, phones, emails, addresses, raw note text) enters audit rows,
  suggestion evidence JSON, or next-action reasons.
- Nothing in this module may ever mark a Case PAID or CLOSED.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, update
from sqlalchemy.orm import Session, joinedload

from app.core.database import utc_now
from app.models.cases import Case, CaseScoreOverride
from app.models.engagement import (
    BorrowerNote,
    ContactAttempt,
    Dispute,
    Payment,
    Promise,
    Visit,
)
from app.models.enums import (
    CaseOutcome,
    CaseStatus,
    ContactChannel,
    ContactStatus,
    DisputeStatus,
    NoteSentiment,
    PaymentStatus,
    PromiseStatus,
    SuggestionStatus,
    UserRole,
)
from app.models.governance import ConfigSetting, RevokedToken, ScoringSuggestion
from app.models.users import LoanAccount, User
from app.services.audit import log_action
from app.services.scoring import (
    ALLOWED_SCORING_FACTORS,
    FACTOR_WEIGHT_CAPS,
    MODEL_VERSION_CONFIG_KEY,
    SCORING_WEIGHTS,
    WEIGHT_CONFIG_KEYS,
    bump_model_version,
    get_active_model_version,
    get_active_weight_map,
    get_score_band,
    load_active_scoring_weights,
    record_risk_score,
    calculate_risk_score,
    validate_scoring_inputs,
)

NEXT_ACTIONS_JSON_PATH = Path(__file__).resolve().parents[1] / "data" / "next_actions.json"
_NEXT_ACTIONS_CACHE: dict[str, Any] = {"mtime": None, "data": None}

DEFAULT_LEARNING_MIN_CASES = 20
DEFAULT_LEARNING_RETENTION_DAYS = 365
MIN_BUCKET_CONTRAST_CASES = 3
MIN_SEPARATION_FOR_SUGGESTION = 0.15
MAX_WEIGHT_DELTA_RATIO = 0.20
DEFAULT_TIMEZONE = "Asia/Kolkata"

FACTOR_LABELS: dict[str, str] = {
    "dpd": "Days past due (DPD)",
    "missed_emis": "Missed EMIs",
    "overdue_amount": "Overdue amount",
    "broken_promises": "Broken promises",
    "days_since_last_payment": "Days since last payment",
}

OUTCOME_ORDER: tuple[CaseOutcome, ...] = (
    CaseOutcome.PAID_IN_FULL,
    CaseOutcome.PARTIAL_PAID,
    CaseOutcome.PROMISE_KEPT,
    CaseOutcome.PROMISE_BROKEN,
    CaseOutcome.NO_CONTACT,
    CaseOutcome.DISPUTED,
    CaseOutcome.STILL_OPEN,
)

POSITIVE_OUTCOMES: frozenset[CaseOutcome] = frozenset(
    {CaseOutcome.PAID_IN_FULL, CaseOutcome.PARTIAL_PAID, CaseOutcome.PROMISE_KEPT}
)
NEGATIVE_OUTCOMES: frozenset[CaseOutcome] = frozenset(
    {CaseOutcome.PROMISE_BROKEN, CaseOutcome.NO_CONTACT}
)
DECIDED_OUTCOMES: frozenset[CaseOutcome] = POSITIVE_OUTCOMES | NEGATIVE_OUTCOMES

_DIGITAL_CHANNELS: frozenset[ContactChannel] = frozenset(
    {ContactChannel.WHATSAPP, ContactChannel.SMS, ContactChannel.EMAIL}
)
_UNANSWERED_CALL_OUTCOMES: frozenset[str] = frozenset(
    {"no answer", "switched off", "number busy"}
)
_UNREACHABLE_VISIT_OUTCOMES: frozenset[str] = frozenset(
    {"premises locked", "address not found"}
)

_PHONE_SCRUB_RE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")
_EMAIL_SCRUB_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class LearningError(ValueError):
    """Domain error carrying an HTTP status code for learning loop endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _scrub_note(text: str) -> str:
    cleaned = _PHONE_SCRUB_RE.sub("[REDACTED]", text.strip())
    return _EMAIL_SCRUB_RE.sub("[REDACTED]", cleaned)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _get_config_int(session: Session, key: str, default: int, *, minimum: int = 1) -> int:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == key).first()
    if row is None or not str(row[0]).strip():
        return default
    try:
        return max(minimum, int(str(row[0]).strip()))
    except ValueError:
        return default


def get_learning_min_cases(session: Session) -> int:
    """Return minimum decided cases required before any weight suggestion is produced."""
    return _get_config_int(session, "learning_min_cases", DEFAULT_LEARNING_MIN_CASES, minimum=1)


def get_learning_retention_days(session: Session) -> int:
    """Return retention window in days for expired overrides and old rejected suggestions."""
    return _get_config_int(
        session,
        "learning_retention_days",
        DEFAULT_LEARNING_RETENTION_DAYS,
        minimum=1,
    )


def _get_timezone(session: Session) -> ZoneInfo:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == "timezone").first()
    tz_name = str(row[0]).strip() if row and row[0] else DEFAULT_TIMEZONE
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def _fmt_weight(value: float) -> str:
    rounded = round(float(value), 1)
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:.1f}"


def _format_case_ref(case_id: int) -> str:
    return f"CASE-{case_id:04d}"


def _bound_proposed_weight(current_weight: float, factor: str, delta_ratio: float) -> float:
    """Compute proposed weight strictly within +-20% of current and [0, cap], rounding inward."""
    cap = FACTOR_WEIGHT_CAPS[factor]
    clamped_ratio = max(-MAX_WEIGHT_DELTA_RATIO, min(MAX_WEIGHT_DELTA_RATIO, delta_ratio))
    raw_target = current_weight * (1.0 + clamped_ratio)
    lo_bound = max(0.0, current_weight * (1.0 - MAX_WEIGHT_DELTA_RATIO))
    hi_bound = min(cap, current_weight * (1.0 + MAX_WEIGHT_DELTA_RATIO))
    bounded = max(lo_bound, min(hi_bound, raw_target))
    if bounded >= current_weight:
        # Floor to 0.1 so rounding never pushes above +20% or cap.
        return round(math.floor(bounded * 10 + 1e-9) / 10, 1)
    # Ceil to 0.1 so rounding never pushes below -20% or 0.
    return round(math.ceil(bounded * 10 - 1e-9) / 10, 1)


def _extract_call_outcome(attempt: ContactAttempt) -> str:
    msg = (attempt.message or "").strip()
    if not msg:
        return ""
    return msg.split("\n", 1)[0].strip().lower()


def classify_case_outcome(
    *,
    case: Case,
    account: LoanAccount,
    confirmed_paid: Decimal,
    promises: list[Promise],
    visits: list[Visit],
    contacts: list[ContactAttempt],
    disputes: list[Dispute],
) -> CaseOutcome:
    """Derive one deterministic outcome strictly from confirmed DB rows (never guesses)."""
    overdue = Decimal(str(account.overdue_amount or 0))
    if confirmed_paid > Decimal("0") and (overdue <= Decimal("0") or confirmed_paid >= overdue):
        return CaseOutcome.PAID_IN_FULL

    has_active_dispute = case.status == CaseStatus.DISPUTED or any(
        d.status in (DisputeStatus.OPEN, DisputeStatus.IN_REVIEW) for d in disputes
    )
    if has_active_dispute:
        return CaseOutcome.DISPUTED

    resolved_promises = [
        p for p in promises if p.status in (PromiseStatus.KEPT, PromiseStatus.BROKEN)
    ]
    resolved_promises.sort(
        key=lambda p: (
            _as_utc(p.resolved_at) or datetime.min.replace(tzinfo=timezone.utc),
            p.id,
        )
    )
    if resolved_promises and resolved_promises[-1].status == PromiseStatus.KEPT:
        return CaseOutcome.PROMISE_KEPT

    if confirmed_paid > Decimal("0"):
        return CaseOutcome.PARTIAL_PAID

    if any(p.status == PromiseStatus.BROKEN for p in promises):
        return CaseOutcome.PROMISE_BROKEN

    has_any_promise = any(p.status != PromiseStatus.CANCELLED for p in promises)
    if not has_any_promise:
        calls = [c for c in contacts if c.channel == ContactChannel.CALL]
        digital_sent = [
            c
            for c in contacts
            if c.channel in _DIGITAL_CHANNELS and c.status == ContactStatus.SENT
        ]
        all_calls_unanswered = all(_extract_call_outcome(c) in _UNANSWERED_CALL_OUTCOMES for c in calls)
        all_visits_unreachable = all(
            (v.outcome or "").strip().lower() in _UNREACHABLE_VISIT_OUTCOMES for v in visits
        )
        if (calls or visits) and all_calls_unanswered and all_visits_unreachable:
            return CaseOutcome.NO_CONTACT
        if len(digital_sent) >= 2 and not calls and not visits:
            return CaseOutcome.NO_CONTACT

    return CaseOutcome.STILL_OPEN


def _compute_factor_exposure(account: LoanAccount, *, ref_date: date, broken_count: int) -> dict[str, float]:
    """Return normalized [0, 1] exposure per allowed scoring factor (no protected attributes)."""
    dpd_cap = float(SCORING_WEIGHTS["dpd"]["cap"])
    emi_cap = float(SCORING_WEIGHTS["missed_emis"]["cap"])
    amt_cap = float(SCORING_WEIGHTS["overdue_amount"]["cap"])
    bp_cap = float(SCORING_WEIGHTS["broken_promises"]["cap"])
    days_cap = float(SCORING_WEIGHTS["days_since_last_payment"]["cap"])

    if account.last_payment_date is None:
        days_ratio = 1.0
    else:
        days_since = max(0, (ref_date - account.last_payment_date).days)
        days_ratio = min(days_since / days_cap, 1.0)

    return {
        "dpd": min(max(0, int(account.dpd or 0)) / dpd_cap, 1.0),
        "missed_emis": min(max(0, int(account.missed_emis or 0)) / emi_cap, 1.0),
        "overdue_amount": min(max(0.0, float(account.overdue_amount or 0)) / amt_cap, 1.0),
        "broken_promises": min(max(0, broken_count) / bp_cap, 1.0),
        "days_since_last_payment": days_ratio,
    }


def _empty_counts() -> dict[str, int]:
    return {outcome.value: 0 for outcome in OUTCOME_ORDER}


def _counts_to_rates(counts: dict[str, int], total: int) -> dict[str, float]:
    if total <= 0:
        return {outcome.value: 0.0 for outcome in OUTCOME_ORDER}
    return {outcome.value: round(counts[outcome.value] / total, 4) for outcome in OUTCOME_ORDER}


def _load_case_records(session: Session, *, ref_date: date) -> list[dict[str, Any]]:
    cases = session.query(Case).options(joinedload(Case.account)).order_by(Case.id.asc()).all()
    if not cases:
        return []
    case_ids = [c.id for c in cases]

    confirmed_totals: dict[int, Decimal] = {
        int(cid): Decimal(str(total or 0))
        for cid, total in session.query(Payment.case_id, func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.case_id.in_(case_ids), Payment.status == PaymentStatus.CONFIRMED)
        .group_by(Payment.case_id)
        .all()
    }

    promises_by_case: dict[int, list[Promise]] = {}
    for row in session.query(Promise).filter(Promise.case_id.in_(case_ids)).all():
        promises_by_case.setdefault(row.case_id, []).append(row)

    visits_by_case: dict[int, list[Visit]] = {}
    for row in session.query(Visit).filter(Visit.case_id.in_(case_ids)).all():
        visits_by_case.setdefault(row.case_id, []).append(row)

    contacts_by_case: dict[int, list[ContactAttempt]] = {}
    for row in session.query(ContactAttempt).filter(ContactAttempt.case_id.in_(case_ids)).all():
        contacts_by_case.setdefault(row.case_id, []).append(row)

    disputes_by_case: dict[int, list[Dispute]] = {}
    for row in session.query(Dispute).filter(Dispute.case_id.in_(case_ids)).all():
        disputes_by_case.setdefault(row.case_id, []).append(row)

    records: list[dict[str, Any]] = []
    for case in cases:
        account = case.account
        c_promises = promises_by_case.get(case.id, [])
        c_visits = visits_by_case.get(case.id, [])
        c_contacts = contacts_by_case.get(case.id, [])
        c_disputes = disputes_by_case.get(case.id, [])
        confirmed_paid = confirmed_totals.get(case.id, Decimal("0"))
        outcome = classify_case_outcome(
            case=case,
            account=account,
            confirmed_paid=confirmed_paid,
            promises=c_promises,
            visits=c_visits,
            contacts=c_contacts,
            disputes=c_disputes,
        )
        db_broken = sum(1 for p in c_promises if p.status == PromiseStatus.BROKEN)
        effective_broken = max(int(account.broken_promises or 0), db_broken)
        # Always use the computed risk_score (never a manager override) for analytics.
        band = get_score_band(case.risk_score) if case.risk_score is not None else "LOW"
        exposures = _compute_factor_exposure(
            account,
            ref_date=ref_date,
            broken_count=effective_broken,
        )
        records.append(
            {
                "case_id": case.id,
                "band": band,
                "outcome": outcome,
                "exposures": exposures,
            }
        )
    return records


def compute_outcome_analytics(
    session: Session,
    *,
    reference_date: date | None = None,
    min_cases_override: int | None = None,
) -> dict[str, Any]:
    """Compute real outcome counts/rates by score band and scoring factor (zero PII)."""
    tz = _get_timezone(session)
    ref_date = reference_date or utc_now().astimezone(tz).date()
    min_cases = (
        max(1, int(min_cases_override))
        if min_cases_override is not None
        else get_learning_min_cases(session)
    )
    active_weights = get_active_weight_map(session)
    model_version = get_active_model_version(session)
    records = _load_case_records(session, ref_date=ref_date)

    overall_counts = _empty_counts()
    decided_cases = 0
    for rec in records:
        overall_counts[rec["outcome"].value] += 1
        if rec["outcome"] in DECIDED_OUTCOMES:
            decided_cases += 1

    enough_data = decided_cases >= min_cases
    message = (
        f"Rule-weight tuning ready using {decided_cases} decided cases (minimum {min_cases})."
        if enough_data
        else (
            f"Not enough data yet ({decided_cases} of {min_cases} decided cases required). "
            "No suggestions will be generated until the minimum sample is reached."
        )
    )

    by_score_band: list[dict[str, Any]] = []
    for band in ("HIGH", "MEDIUM", "LOW"):
        subset = [r for r in records if r["band"] == band]
        counts = _empty_counts()
        decided = 0
        for rec in subset:
            counts[rec["outcome"].value] += 1
            if rec["outcome"] in DECIDED_OUTCOMES:
                decided += 1
        by_score_band.append(
            {
                "band": band,
                "sample_size": len(subset),
                "decided_count": decided,
                "has_min_sample": decided >= min_cases,
                "counts": counts,
                "rates": _counts_to_rates(counts, len(subset)),
            }
        )

    by_factor: list[dict[str, Any]] = []
    for factor in ALLOWED_SCORING_FACTORS:
        buckets_out: list[dict[str, Any]] = []
        high_bad_rate: float | None = None
        low_bad_rate: float | None = None
        high_decided = 0
        low_decided = 0

        for bucket_key, bucket_label, pred in (
            ("HIGH_EXPOSURE", "High exposure (>= 50% of cap)", lambda x: x >= 0.5),
            ("LOW_EXPOSURE", "Low exposure (< 50% of cap)", lambda x: x < 0.5),
        ):
            subset = [r for r in records if pred(r["exposures"][factor])]
            counts = _empty_counts()
            pos = 0
            neg = 0
            for rec in subset:
                counts[rec["outcome"].value] += 1
                if rec["outcome"] in POSITIVE_OUTCOMES:
                    pos += 1
                elif rec["outcome"] in NEGATIVE_OUTCOMES:
                    neg += 1
            decided = pos + neg
            bad_rate = round(neg / decided, 4) if decided > 0 else None
            if bucket_key == "HIGH_EXPOSURE":
                high_bad_rate = bad_rate
                high_decided = decided
            else:
                low_bad_rate = bad_rate
                low_decided = decided
            buckets_out.append(
                {
                    "bucket": bucket_key,
                    "label": bucket_label,
                    "sample_size": len(subset),
                    "decided_count": decided,
                    "positive_count": pos,
                    "negative_count": neg,
                    "bad_rate": bad_rate,
                    "counts": counts,
                    "rates": _counts_to_rates(counts, len(subset)),
                }
            )

        has_contrast = (
            high_decided >= MIN_BUCKET_CONTRAST_CASES
            and low_decided >= MIN_BUCKET_CONTRAST_CASES
            and high_bad_rate is not None
            and low_bad_rate is not None
        )
        separation = (
            round(high_bad_rate - low_bad_rate, 4)
            if has_contrast and high_bad_rate is not None and low_bad_rate is not None
            else None
        )
        by_factor.append(
            {
                "factor": factor,
                "label": FACTOR_LABELS[factor],
                "current_weight": active_weights[factor],
                "cap": FACTOR_WEIGHT_CAPS[factor],
                "buckets": buckets_out,
                "separation": separation,
                "has_min_contrast": has_contrast,
            }
        )

    return {
        "model_version": model_version,
        "active_weights": active_weights,
        "weight_caps": dict(FACTOR_WEIGHT_CAPS),
        "min_cases": min_cases,
        "total_cases": len(records),
        "decided_cases": decided_cases,
        "enough_data": enough_data,
        "message": message,
        "overall_counts": overall_counts,
        "by_score_band": by_score_band,
        "by_factor": by_factor,
    }


def _serialize_suggestion(row: ScoringSuggestion, *, users_by_id: dict[int, User] | None = None) -> dict[str, Any]:
    decider = users_by_id.get(row.decided_by) if (users_by_id and row.decided_by) else None
    return {
        "id": row.id,
        "factor": row.factor,
        "factor_label": FACTOR_LABELS.get(row.factor, row.factor),
        "current_weight": round(float(row.current_weight), 1),
        "proposed_weight": round(float(row.proposed_weight), 1),
        "delta": round(float(row.proposed_weight) - float(row.current_weight), 1),
        "delta_pct": (
            round(((float(row.proposed_weight) - float(row.current_weight)) / float(row.current_weight)) * 100, 1)
            if float(row.current_weight) > 0
            else 0.0
        ),
        "evidence": dict(row.evidence or {}),
        "status": row.status.value,
        "created_at": _as_utc(row.created_at),
        "decided_by": row.decided_by,
        "decided_by_name": decider.full_name if decider else None,
        "decided_at": _as_utc(row.decided_at),
        "decision_note": row.decision_note,
    }


def list_scoring_suggestions(
    session: Session,
    *,
    status_filter: SuggestionStatus | None = None,
) -> list[dict[str, Any]]:
    """Return rule-weight tuning suggestions newest first with optional status filter."""
    query = session.query(ScoringSuggestion)
    if status_filter is not None:
        query = query.filter(ScoringSuggestion.status == status_filter)
    rows = query.order_by(ScoringSuggestion.id.desc()).all()
    decider_ids = {r.decided_by for r in rows if r.decided_by is not None}
    users_by_id = (
        {u.id: u for u in session.query(User).filter(User.id.in_(decider_ids)).all()}
        if decider_ids
        else {}
    )
    return [_serialize_suggestion(row, users_by_id=users_by_id) for row in rows]


def run_learning_suggestions(session: Session, *, actor: User) -> dict[str, Any]:
    """Recompute rule-weight tuning suggestions from real outcomes without altering weights."""
    if actor.role not in (UserRole.L1_MANAGER, UserRole.EXECUTIVE):
        raise LearningError(403, "Only L1 Managers and Executives can run learning recomputation.")

    analytics = compute_outcome_analytics(session)
    now = utc_now()
    created_items: list[ScoringSuggestion] = []
    superseded_count = 0

    if not analytics["enough_data"]:
        log_action(
            session,
            action="LEARNING_RUN",
            entity_type="scoring_suggestion",
            entity_id=None,
            actor_id=actor.id,
            actor_role=actor.role.value,
            details={
                "enough_data": False,
                "decided_cases": analytics["decided_cases"],
                "min_cases": analytics["min_cases"],
                "created_count": 0,
                "superseded_count": 0,
                "model_version": analytics["model_version"],
            },
        )
        session.commit()
        return {
            "enough_data": False,
            "min_cases": analytics["min_cases"],
            "decided_cases": analytics["decided_cases"],
            "model_version": analytics["model_version"],
            "created_count": 0,
            "superseded_count": 0,
            "message": analytics["message"],
            "suggestions": [],
        }

    for entry in analytics["by_factor"]:
        factor = entry["factor"]
        separation = entry["separation"]
        if not entry["has_min_contrast"] or separation is None:
            continue
        if abs(separation) < MIN_SEPARATION_FOR_SUGGESTION:
            continue

        current_weight = float(entry["current_weight"])
        if current_weight <= 0.0:
            continue
        delta_ratio = max(-MAX_WEIGHT_DELTA_RATIO, min(MAX_WEIGHT_DELTA_RATIO, separation * 0.4))
        proposed_weight = _bound_proposed_weight(current_weight, factor, delta_ratio)
        if abs(proposed_weight - current_weight) < 0.5:
            continue

        high_bucket = next(b for b in entry["buckets"] if b["bucket"] == "HIGH_EXPOSURE")
        low_bucket = next(b for b in entry["buckets"] if b["bucket"] == "LOW_EXPOSURE")
        direction = "increase" if proposed_weight > current_weight else "decrease"
        high_pct = round(float(high_bucket["bad_rate"] or 0.0) * 100, 1)
        low_pct = round(float(low_bucket["bad_rate"] or 0.0) * 100, 1)

        evidence = {
            "model_version": analytics["model_version"],
            "decided_cases": analytics["decided_cases"],
            "min_cases": analytics["min_cases"],
            "high_count": high_bucket["decided_count"],
            "high_positive_count": high_bucket["positive_count"],
            "high_negative_count": high_bucket["negative_count"],
            "high_bad_rate": high_bucket["bad_rate"],
            "low_count": low_bucket["decided_count"],
            "low_positive_count": low_bucket["positive_count"],
            "low_negative_count": low_bucket["negative_count"],
            "low_bad_rate": low_bucket["bad_rate"],
            "separation": separation,
            "cap": FACTOR_WEIGHT_CAPS[factor],
            "method": "rule-weight tuning from outcomes",
            "rationale": (
                f"High-exposure cases ended in broken/no-contact {high_pct}% of the time "
                f"(n={high_bucket['decided_count']}) versus {low_pct}% for low-exposure cases "
                f"(n={low_bucket['decided_count']}). Proposed a small {direction} within +/-20%."
            ),
        }

        old_pending = (
            session.query(ScoringSuggestion)
            .filter(
                ScoringSuggestion.factor == factor,
                ScoringSuggestion.status == SuggestionStatus.PENDING,
            )
            .all()
        )
        for old in old_pending:
            old.status = SuggestionStatus.REJECTED
            old.decided_by = actor.id
            old.decided_at = now
            old.decision_note = "Superseded by newer learning run."
            superseded_count += 1

        suggestion = ScoringSuggestion(
            factor=factor,
            current_weight=round(current_weight, 1),
            proposed_weight=proposed_weight,
            evidence=evidence,
            status=SuggestionStatus.PENDING,
            created_at=now,
        )
        session.add(suggestion)
        session.flush()
        created_items.append(suggestion)

    log_action(
        session,
        action="LEARNING_RUN",
        entity_type="scoring_suggestion",
        entity_id=None,
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "enough_data": True,
            "decided_cases": analytics["decided_cases"],
            "min_cases": analytics["min_cases"],
            "created_count": len(created_items),
            "superseded_count": superseded_count,
            "model_version": analytics["model_version"],
        },
    )
    session.commit()

    msg = (
        f"Generated {len(created_items)} pending weight-tuning suggestion(s) from "
        f"{analytics['decided_cases']} decided cases."
        if created_items
        else (
            f"Reviewed {analytics['decided_cases']} decided cases. "
            "No weight change crossed the separation threshold."
        )
    )
    return {
        "enough_data": True,
        "min_cases": analytics["min_cases"],
        "decided_cases": analytics["decided_cases"],
        "model_version": analytics["model_version"],
        "created_count": len(created_items),
        "superseded_count": superseded_count,
        "message": msg,
        "suggestions": [_serialize_suggestion(item) for item in created_items],
    }


def _upsert_config_value(session: Session, key: str, value: str) -> None:
    row = session.query(ConfigSetting).filter(ConfigSetting.key == key).first()
    if row is None:
        session.add(ConfigSetting(key=key, value=value))
    else:
        row.value = value
    session.flush()


def decide_suggestion(
    session: Session,
    *,
    suggestion_id: int,
    decision: str,
    note: str,
    actor: User,
) -> dict[str, Any]:
    """Approve or reject a PENDING suggestion atomically (L1_MANAGER or EXECUTIVE only)."""
    if actor.role not in (UserRole.L1_MANAGER, UserRole.EXECUTIVE):
        raise LearningError(403, "Only L1 Managers and Executives can decide suggestions.")

    clean_decision = (decision or "").strip().upper()
    if clean_decision not in ("APPROVE", "REJECT"):
        raise LearningError(400, "Decision must be APPROVE or REJECT.")

    clean_note = _scrub_note(note or "")
    if len(clean_note) < 3:
        raise LearningError(400, "Decision note is required (at least 3 characters).")

    existing = session.get(ScoringSuggestion, suggestion_id)
    if existing is None:
        raise LearningError(404, "Suggestion not found.")

    target_status = (
        SuggestionStatus.APPROVED if clean_decision == "APPROVE" else SuggestionStatus.REJECTED
    )
    now = utc_now()

    # Conditional update blocks double-approval/replay races.
    updated_rows = session.execute(
        update(ScoringSuggestion)
        .where(
            ScoringSuggestion.id == suggestion_id,
            ScoringSuggestion.status == SuggestionStatus.PENDING,
        )
        .values(
            status=target_status,
            decided_by=actor.id,
            decided_at=now,
            decision_note=clean_note,
        )
    )
    if updated_rows.rowcount != 1:
        session.rollback()
        raise LearningError(409, "This suggestion has already been decided.")

    session.refresh(existing)
    old_version = get_active_model_version(session)
    new_version = old_version

    if clean_decision == "APPROVE":
        try:
            validate_scoring_inputs([existing.factor])
        except ValueError as exc:
            session.rollback()
            raise LearningError(400, str(exc)) from exc

        cap = FACTOR_WEIGHT_CAPS[existing.factor]
        cur_w = float(existing.current_weight)
        prop_w = float(existing.proposed_weight)
        if prop_w < 0.0 or prop_w > cap:
            session.rollback()
            raise LearningError(400, f"Proposed weight exceeds allowed bounds (0 to {cap}).")
        if cur_w > 0 and abs(prop_w - cur_w) > (MAX_WEIGHT_DELTA_RATIO * cur_w) + 1e-6:
            session.rollback()
            raise LearningError(400, "Proposed weight exceeds the +/-20% per-suggestion cap.")

        active_weights = get_active_weight_map(session)
        active_current = float(active_weights[existing.factor])
        if abs(active_current - cur_w) > 0.05:
            session.rollback()
            raise LearningError(
                409,
                "Active weight changed since this suggestion was created. Recompute suggestions first.",
            )

        cfg_key = WEIGHT_CONFIG_KEYS[existing.factor]
        _upsert_config_value(session, cfg_key, _fmt_weight(prop_w))
        new_version = bump_model_version(old_version)
        _upsert_config_value(session, MODEL_VERSION_CONFIG_KEY, new_version)

        log_action(
            session,
            action="LEARNING_WEIGHT_APPROVED",
            entity_type="scoring_suggestion",
            entity_id=str(existing.id),
            actor_id=actor.id,
            actor_role=actor.role.value,
            details={
                "suggestion_id": existing.id,
                "factor": existing.factor,
                "old_weight": round(cur_w, 1),
                "new_weight": round(prop_w, 1),
                "old_model_version": old_version,
                "new_model_version": new_version,
            },
        )
    else:
        log_action(
            session,
            action="LEARNING_WEIGHT_REJECTED",
            entity_type="scoring_suggestion",
            entity_id=str(existing.id),
            actor_id=actor.id,
            actor_role=actor.role.value,
            details={
                "suggestion_id": existing.id,
                "factor": existing.factor,
                "current_weight": round(float(existing.current_weight), 1),
                "proposed_weight": round(float(existing.proposed_weight), 1),
            },
        )

    session.commit()
    return {
        "suggestion": _serialize_suggestion(existing, users_by_id={actor.id: actor}),
        "model_version": new_version,
        "weights_changed": clean_decision == "APPROVE",
    }


def rescore_open_cases(
    session: Session,
    *,
    actor: User,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Rescore open cases only, append risk_scores history, and skip PAID/CLOSED cases."""
    if actor.role not in (UserRole.L1_MANAGER, UserRole.EXECUTIVE):
        raise LearningError(403, "Only L1 Managers and Executives can rescore open cases.")

    tz = _get_timezone(session)
    ref_date = reference_date or utc_now().astimezone(tz).date()
    active_weights = load_active_scoring_weights(session)
    model_version = get_active_model_version(session)

    cases = session.query(Case).options(joinedload(Case.account)).order_by(Case.id.asc()).all()
    rescored_count = 0
    skipped_closed_count = 0
    moved_bands_count = 0
    band_moves: list[dict[str, Any]] = []

    broken_rows = dict(
        session.query(Promise.case_id, func.count(Promise.id))
        .filter(Promise.status == PromiseStatus.BROKEN)
        .group_by(Promise.case_id)
        .all()
    )

    for case in cases:
        if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
            skipped_closed_count += 1
            continue

        old_score = case.risk_score
        old_band = get_score_band(old_score) if old_score is not None else None
        account = case.account
        effective_broken = max(int(account.broken_promises or 0), int(broken_rows.get(case.id, 0)))
        result = calculate_risk_score(
            dpd=account.dpd,
            missed_emis=account.missed_emis,
            overdue_amount=account.overdue_amount,
            broken_promises=effective_broken,
            last_payment_date=account.last_payment_date,
            reference_date=ref_date,
            weights=active_weights,
        )
        entry = record_risk_score(
            session,
            case=case,
            score_result=result,
            model_version=model_version,
        )
        new_band = get_score_band(entry.score)
        rescored_count += 1
        if old_band is not None and old_band != new_band:
            moved_bands_count += 1
            if len(band_moves) < 100:
                band_moves.append(
                    {
                        "case_reference": _format_case_ref(case.id),
                        "old_score": old_score,
                        "new_score": entry.score,
                        "old_band": old_band,
                        "new_band": new_band,
                    }
                )

    log_action(
        session,
        action="CASES_RESCORED",
        entity_type="scoring_model",
        entity_id=model_version,
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "model_version": model_version,
            "rescored_count": rescored_count,
            "skipped_closed_count": skipped_closed_count,
            "moved_bands_count": moved_bands_count,
        },
    )
    session.commit()
    return {
        "model_version": model_version,
        "rescored_count": rescored_count,
        "skipped_closed_count": skipped_closed_count,
        "moved_bands_count": moved_bands_count,
        "band_moves": band_moves,
    }


def load_next_action_rules() -> list[dict[str, Any]]:
    """Load editable next-best-action rules from backend/app/data/next_actions.json (mtime-cached)."""
    if not NEXT_ACTIONS_JSON_PATH.exists():
        return []
    mtime = NEXT_ACTIONS_JSON_PATH.stat().st_mtime
    if _NEXT_ACTIONS_CACHE["mtime"] == mtime and _NEXT_ACTIONS_CACHE["data"] is not None:
        return list(_NEXT_ACTIONS_CACHE["data"])
    raw = json.loads(NEXT_ACTIONS_JSON_PATH.read_text(encoding="utf-8"))
    rules = list(raw.get("rules", [])) if isinstance(raw, dict) else []
    _NEXT_ACTIONS_CACHE["mtime"] = mtime
    _NEXT_ACTIONS_CACHE["data"] = rules
    return list(rules)


def get_case_next_actions(session: Session, *, case: Case) -> dict[str, Any]:
    """Compute read-only next-best-action suggestions for a single case (never stored or automated)."""
    case_ref = _format_case_ref(case.id)
    disclaimer = "Suggestions are rule-based hints only. No automated action is taken."
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        return {
            "case_id": case.id,
            "case_reference": case_ref,
            "suggestions": [],
            "disclaimer": disclaimer,
        }

    account = case.account or session.get(LoanAccount, case.account_id)
    borrower = account.borrower if account else None
    tz = _get_timezone(session)
    today_local = utc_now().astimezone(tz).date()

    confirmed_paid = Decimal(
        str(
            session.query(func.coalesce(func.sum(Payment.amount), 0))
            .filter(Payment.case_id == case.id, Payment.status == PaymentStatus.CONFIRMED)
            .scalar()
            or 0
        )
    )
    promises = session.query(Promise).filter(Promise.case_id == case.id).all()
    visits = session.query(Visit).filter(Visit.case_id == case.id).all()
    contacts = session.query(ContactAttempt).filter(ContactAttempt.case_id == case.id).all()
    disputes = session.query(Dispute).filter(Dispute.case_id == case.id).all()
    notes = (
        session.query(BorrowerNote)
        .filter(BorrowerNote.case_id == case.id)
        .order_by(BorrowerNote.created_at.desc(), BorrowerNote.id.desc())
        .all()
    )

    db_broken = sum(1 for p in promises if p.status == PromiseStatus.BROKEN)
    broken_count = max(int(account.broken_promises or 0) if account else 0, db_broken)
    has_active_dispute = case.status == CaseStatus.DISPUTED or any(
        d.status in (DisputeStatus.OPEN, DisputeStatus.IN_REVIEW) for d in disputes
    )
    digital_sent_count = sum(
        1 for c in contacts if c.channel in _DIGITAL_CHANNELS and c.status == ContactStatus.SENT
    )
    has_answered_call = any(
        c.channel == ContactChannel.CALL
        and _extract_call_outcome(c)
        and _extract_call_outcome(c) not in _UNANSWERED_CALL_OUTCOMES
        for c in contacts
    )
    unanswered_nudges = digital_sent_count if (confirmed_paid <= 0 and not has_answered_call) else 0
    open_promise = next((p for p in promises if p.status == PromiseStatus.OPEN), None)
    promise_days_away = (open_promise.promised_date - today_local).days if open_promise else None
    latest_sentiment = notes[0].sentiment.value if (notes and notes[0].sentiment) else None
    dpd = int(account.dpd or 0) if account else 0
    do_not_contact = bool(borrower.do_not_contact) if borrower else False

    rules = load_next_action_rules()
    suggestions: list[dict[str, Any]] = []

    for rule in rules:
        rule_id = str(rule.get("id", "")).strip()
        cond = rule.get("conditions") or {}
        if not rule_id or not isinstance(cond, dict):
            continue

        matched = False
        evidence: dict[str, Any] = {}

        if cond.get("has_active_dispute") is True:
            if has_active_dispute:
                matched = True
                evidence = {"active_dispute": True}
        elif "broken_promises_min" in cond:
            threshold = int(cond["broken_promises_min"])
            if broken_count >= threshold:
                matched = True
                evidence = {"broken_promises": broken_count}
        elif "broken_promises_exact" in cond:
            if broken_count == int(cond["broken_promises_exact"]):
                matched = True
                evidence = {"broken_promises": broken_count}
        elif "unanswered_nudges_min" in cond:
            threshold = int(cond["unanswered_nudges_min"])
            if unanswered_nudges >= threshold:
                matched = True
                evidence = {"digital_nudges_sent": digital_sent_count}
        elif "hardship_reason_codes" in cond or "hardship_keywords" in cond:
            codes = {str(x).upper() for x in (cond.get("hardship_reason_codes") or [])}
            keywords = [str(x).lower() for x in (cond.get("hardship_keywords") or [])]
            matched_code: str | None = None
            keyword_hit = False
            for note in notes[:5]:
                if note.reason_code and note.reason_code.upper() in codes:
                    matched_code = note.reason_code.upper()
                    break
                lowered_text = (note.text or "").lower()
                if any(kw in lowered_text for kw in keywords if kw):
                    keyword_hit = True
                    break
            if matched_code or keyword_hit:
                matched = True
                # Never echo raw note text; return only structured indicators.
                evidence = (
                    {"reason_code": matched_code}
                    if matched_code
                    else {"hardship_keyword_matched": True}
                )
        elif cond.get("do_not_contact") is True:
            if do_not_contact:
                matched = True
                evidence = {"do_not_contact": True}
        elif "open_promise_due_within_days" in cond:
            days_limit = int(cond["open_promise_due_within_days"])
            if promise_days_away is not None and 0 <= promise_days_away <= days_limit:
                matched = True
                evidence = {"days_until_due": promise_days_away}
        elif "dpd_min" in cond and "max_visits" in cond:
            if dpd >= int(cond["dpd_min"]) and len(visits) <= int(cond["max_visits"]):
                matched = True
                evidence = {"dpd": dpd, "visits": len(visits)}
        elif "latest_sentiment" in cond:
            if latest_sentiment == str(cond["latest_sentiment"]).upper():
                matched = True
                evidence = {"latest_sentiment": latest_sentiment}

        if matched:
            suggestions.append(
                {
                    "rule_id": rule_id,
                    "priority": str(rule.get("priority", "LOW")).upper(),
                    "action": str(rule.get("action", "")).strip(),
                    "reason": str(rule.get("reason", "")).strip(),
                    "evidence": evidence,
                }
            )

    priority_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    suggestions.sort(key=lambda item: priority_rank.get(item["priority"], 9))
    return {
        "case_id": case.id,
        "case_reference": case_ref,
        "suggestions": suggestions,
        "disclaimer": disclaimer,
    }


def cleanup_expired_learning_records(
    session: Session,
    *,
    retention_days: int | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Prune expired/revoked score overrides, old rejected suggestions, and expired revoked tokens."""
    effective_days = (
        max(1, int(retention_days))
        if retention_days is not None
        else get_learning_retention_days(session)
    )
    current = _as_utc(now) or utc_now()
    cutoff = current - timedelta(days=effective_days)

    deleted_overrides = int(
        session.query(CaseScoreOverride)
        .filter(
            or_(
                CaseScoreOverride.expires_at < cutoff,
                CaseScoreOverride.revoked_at < cutoff,
            )
        )
        .delete(synchronize_session=False)
    )
    # Never delete APPROVED or PENDING suggestions (needed for governance trail / active review).
    deleted_suggestions = int(
        session.query(ScoringSuggestion)
        .filter(
            ScoringSuggestion.status == SuggestionStatus.REJECTED,
            func.coalesce(ScoringSuggestion.decided_at, ScoringSuggestion.created_at) < cutoff,
        )
        .delete(synchronize_session=False)
    )
    deleted_tokens = int(
        session.query(RevokedToken)
        .filter(RevokedToken.expires_at < cutoff)
        .delete(synchronize_session=False)
    )

    if deleted_overrides or deleted_suggestions or deleted_tokens:
        log_action(
            session,
            action="LEARNING_RECORDS_PRUNED",
            entity_type="retention_cleanup",
            entity_id=None,
            actor_id=None,
            actor_role="SYSTEM_SCHEDULER",
            details={
                "retention_days": effective_days,
                "deleted_overrides": deleted_overrides,
                "deleted_suggestions": deleted_suggestions,
                "deleted_revoked_tokens": deleted_tokens,
            },
        )
        session.commit()
    else:
        session.rollback()

    return {
        "retention_days": effective_days,
        "deleted_overrides": deleted_overrides,
        "deleted_suggestions": deleted_suggestions,
        "deleted_revoked_tokens": deleted_tokens,
    }
