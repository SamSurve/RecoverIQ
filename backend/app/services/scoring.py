"""Explainable rule-based risk scoring service (0-100 with human-readable reasons)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.cases import Case, RiskScore
from app.models.enums import PromiseStatus
from app.models.engagement import Promise

MODEL_VERSION = "rules-v1"

# Tunable weights summing to 100 points.
SCORING_WEIGHTS: dict[str, dict[str, float]] = {
    "dpd": {"cap": 90.0, "max_points": 35.0},
    "missed_emis": {"cap": 3.0, "max_points": 20.0},
    "overdue_amount": {"cap": 50000.0, "max_points": 15.0},
    "broken_promises": {"cap": 2.0, "points_each": 7.5},
    "days_since_last_payment": {"cap": 90.0, "max_points": 15.0},
}


def _fmt_points(value: float) -> str:
    """Format point contribution concisely (e.g. 35, 14.4, 7.5)."""
    rounded = round(value, 1)
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:.1f}"


def get_score_band(score: int) -> str:
    """Map numeric risk score (0-100) to HIGH (60+), MEDIUM (35-59), or LOW (<35)."""
    if score >= 60:
        return "HIGH"
    if score >= 35:
        return "MEDIUM"
    return "LOW"


def calculate_risk_score(
    *,
    dpd: int,
    missed_emis: int,
    overdue_amount: Decimal | float | int,
    broken_promises: int = 0,
    last_payment_date: date | None = None,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Calculate a 0-100 explainable risk score and human-readable factor reasons."""
    ref_date = reference_date or datetime.now(timezone.utc).date()
    reasons: list[str] = []
    total = 0.0

    safe_dpd = max(0, int(dpd))
    dpd_cfg = SCORING_WEIGHTS["dpd"]
    dpd_pts = min(safe_dpd / dpd_cfg["cap"], 1.0) * dpd_cfg["max_points"]
    total += dpd_pts
    if dpd_pts > 0:
        reasons.append(f"DPD {safe_dpd} days (+{_fmt_points(dpd_pts)})")

    safe_missed = max(0, int(missed_emis))
    emi_cfg = SCORING_WEIGHTS["missed_emis"]
    emi_pts = min(safe_missed / emi_cfg["cap"], 1.0) * emi_cfg["max_points"]
    total += emi_pts
    if emi_pts > 0:
        label = "EMI" if safe_missed == 1 else "EMIs"
        reasons.append(f"{safe_missed} missed {label} (+{_fmt_points(emi_pts)})")

    safe_overdue = max(0.0, float(overdue_amount))
    amt_cfg = SCORING_WEIGHTS["overdue_amount"]
    amt_pts = min(safe_overdue / amt_cfg["cap"], 1.0) * amt_cfg["max_points"]
    total += amt_pts
    if amt_pts > 0:
        reasons.append(f"Overdue Rs {safe_overdue:,.0f} (+{_fmt_points(amt_pts)})")

    safe_broken = max(0, int(broken_promises))
    bp_cfg = SCORING_WEIGHTS["broken_promises"]
    bp_pts = min(float(safe_broken), bp_cfg["cap"]) * bp_cfg["points_each"]
    total += bp_pts
    if bp_pts > 0:
        label = "promise" if safe_broken == 1 else "promises"
        reasons.append(f"{safe_broken} broken {label} (+{_fmt_points(bp_pts)})")

    days_cfg = SCORING_WEIGHTS["days_since_last_payment"]
    if last_payment_date is None:
        days_pts = days_cfg["max_points"]
        total += days_pts
        reasons.append(f"No prior payment recorded (+{_fmt_points(days_pts)})")
    else:
        days_since = max(0, (ref_date - last_payment_date).days)
        days_pts = min(days_since / days_cfg["cap"], 1.0) * days_cfg["max_points"]
        total += days_pts
        if days_pts > 0:
            reasons.append(f"{days_since} days since last payment (+{_fmt_points(days_pts)})")

    if not reasons:
        reasons.append("No delinquency indicators (+0)")

    score = max(0, min(100, round(total)))
    return {"score": score, "reasons": reasons}


def count_db_broken_promises(session: Session, case_id: int) -> int:
    """Count BROKEN promise rows recorded for a case in the promises table."""
    return (
        session.query(Promise)
        .filter(Promise.case_id == case_id, Promise.status == PromiseStatus.BROKEN)
        .count()
    )


def record_risk_score(
    session: Session,
    *,
    case: Case,
    score_result: dict[str, Any],
    model_version: str = MODEL_VERSION,
) -> RiskScore:
    """Append a new risk_scores history row (never overwrite) and update cases.risk_score."""
    score = max(0, min(100, int(score_result["score"])))
    reasons = list(score_result["reasons"])
    entry = RiskScore(
        case_id=case.id,
        score=score,
        reasons=reasons,
        model_version=model_version,
    )
    session.add(entry)
    case.risk_score = score
    session.flush()
    return entry
