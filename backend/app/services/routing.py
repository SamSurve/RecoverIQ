"""Channel routing decision service and DPD bucket helpers (Module 4)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.models.cases import Case
from app.models.enums import CaseChannel
from app.models.governance import ConfigSetting
from app.models.users import User
from app.services.audit import log_action

DEFAULT_FIELD_SCORE_THRESHOLD = 50
DEFAULT_MAX_CASES_PER_AGENT = 25
DEFAULT_DPD_BUCKETS = "1-30,31-60,61-90,90+"


def _get_config_value(session: Session, key: str) -> str | None:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == key).first()
    return row[0] if row is not None else None


def get_field_score_threshold(session: Session) -> int:
    """Read configurable field_score_threshold (0-100) from config_settings."""
    raw = _get_config_value(session, "field_score_threshold")
    if raw is None:
        return DEFAULT_FIELD_SCORE_THRESHOLD
    try:
        return max(0, min(100, int(raw.strip())))
    except ValueError:
        return DEFAULT_FIELD_SCORE_THRESHOLD


def get_max_cases_per_agent(session: Session) -> int:
    """Read configurable max_cases_per_agent (>=1) from config_settings."""
    raw = _get_config_value(session, "max_cases_per_agent")
    if raw is None:
        return DEFAULT_MAX_CASES_PER_AGENT
    try:
        return max(1, int(raw.strip()))
    except ValueError:
        return DEFAULT_MAX_CASES_PER_AGENT


def get_dpd_buckets_spec(session: Session) -> str:
    """Read raw comma-separated dpd_buckets setting from config_settings."""
    raw = (_get_config_value(session, "dpd_buckets") or "").strip()
    return raw or DEFAULT_DPD_BUCKETS


def parse_dpd_buckets(buckets_spec: str | None = None) -> list[str]:
    """Return ordered list of DPD bucket labels from a comma-separated spec."""
    source = (buckets_spec or DEFAULT_DPD_BUCKETS).strip()
    tokens = [part.strip() for part in source.split(",") if part.strip()]
    return tokens or ["1-30", "31-60", "61-90", "90+"]


def _matches_bucket_token(dpd: int, token: str) -> bool:
    if token.endswith("+"):
        try:
            lower = int(token[:-1].strip())
        except ValueError:
            return False
        return dpd >= lower
    if "-" in token:
        parts = token.split("-", 1)
        try:
            lower = int(parts[0].strip())
            upper = int(parts[1].strip())
        except ValueError:
            return False
        return lower <= dpd <= upper
    return False


def get_dpd_bucket(dpd: int, buckets_spec: str | None = None) -> str:
    """Map numeric days-past-due to its configured ageing bucket (e.g. 1-30, 90+)."""
    safe_dpd = max(0, int(dpd))
    if safe_dpd == 0:
        return "0"

    for token in parse_dpd_buckets(buckets_spec):
        if _matches_bucket_token(safe_dpd, token):
            return token

    # Fall back to standard ageing bands if custom config omits a range.
    if safe_dpd <= 30:
        return "1-30"
    if safe_dpd <= 60:
        return "31-60"
    if safe_dpd <= 90:
        return "61-90"
    return "90+"


def decide_channel(score: int, threshold: int) -> tuple[CaseChannel, str]:
    """Decide FIELD vs DIGITAL recovery channel with a readable reason string."""
    if score >= threshold:
        return (
            CaseChannel.FIELD,
            f"Score {score} >= threshold {threshold}, routed to FIELD",
        )
    return (
        CaseChannel.DIGITAL,
        f"Score {score} < threshold {threshold}, routed to DIGITAL",
    )


def route_case(
    session: Session,
    case: Case,
    *,
    actor: User,
    threshold: int | None = None,
    effective_score: int | None = None,
) -> tuple[CaseChannel, str]:
    """Assign a channel to a scored case and append a PII-free CASE_ROUTED audit entry."""
    score_to_use = effective_score if effective_score is not None else case.risk_score
    if score_to_use is None:
        raise ValueError(f"Case {case.id} must be risk-scored before routing.")

    effective_threshold = (
        threshold if threshold is not None else get_field_score_threshold(session)
    )
    channel, reason = decide_channel(score_to_use, effective_threshold)
    score_overridden = effective_score is not None and case.risk_score is not None and effective_score != case.risk_score
    if score_overridden:
        reason = f"{reason} (manager override {score_to_use}, computed {case.risk_score})"
    case.channel = channel
    if channel == CaseChannel.DIGITAL:
        # Digital cases remain unassigned and NEW for the nudge module.
        case.assigned_agent_id = None
    case.updated_at = utc_now()
    session.flush()

    log_action(
        session,
        action="CASE_ROUTED",
        entity_type="case",
        entity_id=str(case.id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "channel": channel.value,
            "score": score_to_use,
            "computed_score": case.risk_score,
            "score_overridden": score_overridden,
            "threshold": effective_threshold,
            "reason": reason,
        },
    )
    return channel, reason
