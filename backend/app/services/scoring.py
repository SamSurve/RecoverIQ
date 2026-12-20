"""Explainable rule-based risk scoring service (0-100 with human-readable reasons)."""

from __future__ import annotations

import copy
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.cases import Case, RiskScore
from app.models.engagement import Promise
from app.models.enums import PromiseStatus
from app.models.governance import DEFAULT_CONFIG_SETTINGS, ConfigSetting

MODEL_VERSION = "rules-v1"
MODEL_VERSION_CONFIG_KEY = "scoring_model_version"

ALLOWED_SCORING_FACTORS: tuple[str, ...] = (
    "dpd",
    "missed_emis",
    "overdue_amount",
    "broken_promises",
    "days_since_last_payment",
)

# Protected attributes and geographic/language proxies strictly barred from scoring.
FORBIDDEN_SCORING_INPUTS: frozenset[str] = frozenset(
    {
        "religion",
        "caste",
        "gender",
        "sex",
        "language",
        "preferred_language",
        "state",
        "region",
        "region_of_origin",
        "ethnicity",
        "race",
        "community",
        "marital_status",
        "nationality",
        "pin_code",
        "city",
    }
)

WEIGHT_CONFIG_KEYS: dict[str, str] = {
    factor: f"scoring_weight_{factor}" for factor in ALLOWED_SCORING_FACTORS
}

# Hard upper bounds so rule-weight tuning can never run away on a single factor.
FACTOR_WEIGHT_CAPS: dict[str, float] = {
    "dpd": 60.0,
    "missed_emis": 45.0,
    "overdue_amount": 40.0,
    "broken_promises": 40.0,
    "days_since_last_payment": 40.0,
}

# Tunable default weights summing to 100 points.
SCORING_WEIGHTS: dict[str, dict[str, float]] = {
    "dpd": {"cap": 90.0, "max_points": 35.0},
    "missed_emis": {"cap": 3.0, "max_points": 20.0},
    "overdue_amount": {"cap": 50000.0, "max_points": 15.0},
    "broken_promises": {"cap": 2.0, "points_each": 7.5},
    "days_since_last_payment": {"cap": 90.0, "max_points": 15.0},
}

_VERSION_RE = re.compile(r"^rules-v(\d+)$")


def validate_scoring_inputs(input_names: Any) -> None:
    """Reject protected attributes, language/state proxies, or unknown scoring inputs."""
    allowed = set(ALLOWED_SCORING_FACTORS)
    for raw_name in input_names:
        name = str(raw_name).strip().lower()
        if name in FORBIDDEN_SCORING_INPUTS:
            raise ValueError(f"Fairness guard blocked forbidden scoring input: '{name}'.")
        if name not in allowed:
            raise ValueError(f"Unknown scoring factor: '{name}'.")


def get_factor_weight_value(factor: str, weights: dict[str, dict[str, float]] | None = None) -> float:
    """Return the total max point weight assigned to one scoring factor."""
    validate_scoring_inputs([factor])
    active = weights if weights is not None else SCORING_WEIGHTS
    cfg = active[factor]
    if factor == "broken_promises":
        return round(float(cfg["points_each"]) * float(cfg["cap"]), 4)
    return round(float(cfg["max_points"]), 4)


def build_weights_from_map(weight_map: dict[str, float]) -> dict[str, dict[str, float]]:
    """Build a validated SCORING_WEIGHTS-shaped dictionary from factor -> max points."""
    validate_scoring_inputs(weight_map.keys())
    built = copy.deepcopy(SCORING_WEIGHTS)
    for factor, raw_weight in weight_map.items():
        val = float(raw_weight)
        cap = FACTOR_WEIGHT_CAPS[factor]
        if val < 0.0 or val > cap:
            raise ValueError(f"Weight for '{factor}' must be between 0 and {cap}.")
        if factor == "broken_promises":
            built[factor]["points_each"] = val / float(built[factor]["cap"])
        else:
            built[factor]["max_points"] = val
    return built


def load_active_scoring_weights(session: Session) -> dict[str, dict[str, float]]:
    """Load approved scoring weights from config_settings, falling back safely to defaults."""
    keys = list(WEIGHT_CONFIG_KEYS.values())
    rows = {
        str(k): str(v)
        for k, v in session.query(ConfigSetting.key, ConfigSetting.value)
        .filter(ConfigSetting.key.in_(keys))
        .all()
    }
    weight_map: dict[str, float] = {}
    for factor in ALLOWED_SCORING_FACTORS:
        cfg_key = WEIGHT_CONFIG_KEYS[factor]
        default_val = float(DEFAULT_CONFIG_SETTINGS[cfg_key])
        raw = rows.get(cfg_key)
        if raw is None:
            weight_map[factor] = default_val
            continue
        try:
            parsed = float(raw.strip())
        except ValueError:
            weight_map[factor] = default_val
            continue
        cap = FACTOR_WEIGHT_CAPS[factor]
        if 0.0 <= parsed <= cap:
            weight_map[factor] = parsed
        else:
            weight_map[factor] = default_val
    return build_weights_from_map(weight_map)


def get_active_weight_map(session: Session) -> dict[str, float]:
    """Return active factor -> max_points mapping from config_settings."""
    active_weights = load_active_scoring_weights(session)
    return {
        factor: round(get_factor_weight_value(factor, active_weights), 2)
        for factor in ALLOWED_SCORING_FACTORS
    }


def get_active_model_version(session: Session) -> str:
    """Return the active rule-based scoring model version (e.g. rules-v1, rules-v2)."""
    row = (
        session.query(ConfigSetting.value)
        .filter(ConfigSetting.key == MODEL_VERSION_CONFIG_KEY)
        .first()
    )
    if row is None or not str(row[0]).strip():
        return MODEL_VERSION
    return str(row[0]).strip()


def bump_model_version(current_version: str) -> str:
    """Increment rules-vN to rules-v(N+1); fall back to rules-v2 if malformed."""
    match = _VERSION_RE.match((current_version or "").strip())
    if not match:
        return "rules-v2"
    return f"rules-v{int(match.group(1)) + 1}"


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
    weights: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Calculate a 0-100 explainable risk score and human-readable factor reasons.

    Fairness rule: protected attributes, language, state, city, and pin_code are
    never accepted or used as scoring inputs.
    """
    active_weights = weights if weights is not None else SCORING_WEIGHTS
    validate_scoring_inputs(active_weights.keys())

    ref_date = reference_date or datetime.now(timezone.utc).date()
    reasons: list[str] = []
    total = 0.0

    safe_dpd = max(0, int(dpd))
    dpd_cfg = active_weights["dpd"]
    dpd_pts = min(safe_dpd / dpd_cfg["cap"], 1.0) * dpd_cfg["max_points"]
    total += dpd_pts
    if dpd_pts > 0:
        reasons.append(f"DPD {safe_dpd} days (+{_fmt_points(dpd_pts)})")

    safe_missed = max(0, int(missed_emis))
    emi_cfg = active_weights["missed_emis"]
    emi_pts = min(safe_missed / emi_cfg["cap"], 1.0) * emi_cfg["max_points"]
    total += emi_pts
    if emi_pts > 0:
        label = "EMI" if safe_missed == 1 else "EMIs"
        reasons.append(f"{safe_missed} missed {label} (+{_fmt_points(emi_pts)})")

    safe_overdue = max(0.0, float(overdue_amount))
    amt_cfg = active_weights["overdue_amount"]
    amt_pts = min(safe_overdue / amt_cfg["cap"], 1.0) * amt_cfg["max_points"]
    total += amt_pts
    if amt_pts > 0:
        reasons.append(f"Overdue Rs {safe_overdue:,.0f} (+{_fmt_points(amt_pts)})")

    safe_broken = max(0, int(broken_promises))
    bp_cfg = active_weights["broken_promises"]
    bp_pts = min(float(safe_broken), bp_cfg["cap"]) * bp_cfg["points_each"]
    total += bp_pts
    if bp_pts > 0:
        label = "promise" if safe_broken == 1 else "promises"
        reasons.append(f"{safe_broken} broken {label} (+{_fmt_points(bp_pts)})")

    days_cfg = active_weights["days_since_last_payment"]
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
