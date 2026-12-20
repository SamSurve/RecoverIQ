"""Temporary manager score overrides stored separately from computed risk_scores.

Invariants:
- An override NEVER overwrites cases.risk_score or any risk_scores history row.
- Active overrides (revoked_at IS NULL AND expires_at > now) govern queue ordering,
  band filtering, and routing/allocation while active.
- Audit rows (SCORE_OVERRIDDEN, SCORE_OVERRIDE_REVOKED, SCORE_OVERRIDE_EXPIRED) store
  IDs and numbers only (never borrower PII and never freeform reason text).
- PAID and CLOSED cases cannot be overridden or have overrides revoked.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.models.cases import Case, CaseScoreOverride
from app.models.enums import CaseStatus, UserRole
from app.models.users import User
from app.services.audit import log_action
from app.services.scoring import get_score_band

BAND_TO_DEFAULT_SCORE: dict[str, int] = {
    "HIGH": 75,
    "MEDIUM": 47,
    "LOW": 20,
}

L2_MAX_OVERRIDE_DELTA = 30
MIN_OVERRIDE_REASON_LEN = 10
MIN_EXPIRES_DAYS = 1
MAX_EXPIRES_DAYS = 30
DEFAULT_EXPIRES_DAYS = 7

_PHONE_SCRUB_RE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")
_EMAIL_SCRUB_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class OverrideError(ValueError):
    """Domain error carrying an HTTP status code for score-override endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _scrub_reason(text: str) -> str:
    cleaned = _PHONE_SCRUB_RE.sub("[REDACTED]", text.strip())
    return _EMAIL_SCRUB_RE.sub("[REDACTED]", cleaned)


def effective_score_sql_expr(*, now: datetime | None = None):
    """Return a portable SQLAlchemy COALESCE expression using active override score if any."""
    current = _as_utc(now) or utc_now()
    subq = (
        select(CaseScoreOverride.override_score)
        .where(
            CaseScoreOverride.case_id == Case.id,
            CaseScoreOverride.revoked_at.is_(None),
            CaseScoreOverride.expires_at > current,
        )
        .order_by(CaseScoreOverride.id.desc())
        .limit(1)
        .correlate(Case)
        .scalar_subquery()
    )
    return func.coalesce(subq, Case.risk_score)


def expire_stale_score_overrides(
    session: Session,
    *,
    now: datetime | None = None,
    commit: bool = True,
) -> int:
    """Audit SCORE_OVERRIDE_EXPIRED once for any override past expires_at without revocation."""
    current = _as_utc(now) or utc_now()
    stale = (
        session.query(CaseScoreOverride)
        .filter(
            CaseScoreOverride.revoked_at.is_(None),
            CaseScoreOverride.expires_at <= current,
            CaseScoreOverride.expired_audited_at.is_(None),
        )
        .order_by(CaseScoreOverride.id.asc())
        .all()
    )
    if not stale:
        return 0

    for row in stale:
        row.expired_audited_at = current
        session.flush()
        log_action(
            session,
            action="SCORE_OVERRIDE_EXPIRED",
            entity_type="case_score_override",
            entity_id=str(row.id),
            actor_id=None,
            actor_role="SYSTEM_SCHEDULER",
            details={
                "override_id": row.id,
                "case_id": row.case_id,
                "original_score": row.original_score,
                "override_score": row.override_score,
            },
        )
    if commit:
        session.commit()
    return len(stale)


def get_active_override_map(
    session: Session,
    case_ids: list[int],
    *,
    now: datetime | None = None,
) -> dict[int, CaseScoreOverride]:
    """Return {case_id: active CaseScoreOverride} for the given case IDs."""
    if not case_ids:
        return {}
    current = _as_utc(now) or utc_now()
    rows = (
        session.query(CaseScoreOverride)
        .filter(
            CaseScoreOverride.case_id.in_(case_ids),
            CaseScoreOverride.revoked_at.is_(None),
            CaseScoreOverride.expires_at > current,
        )
        .order_by(CaseScoreOverride.id.desc())
        .all()
    )
    result: dict[int, CaseScoreOverride] = {}
    for row in rows:
        if row.case_id not in result:
            result[row.case_id] = row
    return result


def get_active_override_for_case(
    session: Session,
    case_id: int,
    *,
    now: datetime | None = None,
) -> CaseScoreOverride | None:
    """Return the active score override row for one case, if any."""
    return get_active_override_map(session, [case_id], now=now).get(case_id)


def get_effective_score(case: Case, override: CaseScoreOverride | None) -> int | None:
    """Return override_score while active, otherwise the computed case.risk_score."""
    if override is not None:
        return int(override.override_score)
    return case.risk_score


def load_users_for_overrides(
    session: Session,
    overrides: list[CaseScoreOverride],
) -> dict[int, User]:
    """Batch-load creator user rows for serialized override badges."""
    user_ids = {row.created_by for row in overrides if row.created_by is not None}
    if not user_ids:
        return {}
    return {u.id: u for u in session.query(User).filter(User.id.in_(user_ids)).all()}


def serialize_override(
    override: CaseScoreOverride | None,
    *,
    users_by_id: dict[int, User] | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Serialize an override row with computed bands and creator display metadata."""
    if override is None:
        return None
    current = _as_utc(now) or utc_now()
    expires_utc = _as_utc(override.expires_at)
    is_active = bool(override.revoked_at is None and expires_utc is not None and expires_utc > current)
    creator = users_by_id.get(override.created_by) if users_by_id else None
    return {
        "id": override.id,
        "case_id": override.case_id,
        "original_score": int(override.original_score),
        "override_score": int(override.override_score),
        "original_band": get_score_band(int(override.original_score)),
        "override_band": get_score_band(int(override.override_score)),
        "delta": int(override.override_score) - int(override.original_score),
        "reason": override.reason,
        "created_by": override.created_by,
        "created_by_name": creator.full_name if creator else None,
        "created_by_role": creator.role.value if creator else None,
        "created_at": _as_utc(override.created_at),
        "expires_at": expires_utc,
        "revoked_at": _as_utc(override.revoked_at),
        "active": is_active,
    }


def create_score_override(
    session: Session,
    *,
    case: Case,
    manager: User,
    new_band: str | None = None,
    new_score: int | None = None,
    reason: str,
    expires_in_days: int = DEFAULT_EXPIRES_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create a temporary manager override without modifying computed score or risk_scores history."""
    if manager.role not in (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE):
        raise OverrideError(403, "Only managers and executives can override risk scores.")
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise OverrideError(409, f"Cannot override score on a {case.status.value} case.")
    if case.risk_score is None:
        raise OverrideError(409, "Case must be risk-scored before setting an override.")

    has_band = new_band is not None and str(new_band).strip() != ""
    has_score = new_score is not None
    if has_band == has_score:
        raise OverrideError(400, "Provide exactly one of new_band or new_score.")

    clean_reason = _scrub_reason(reason or "")
    if len(clean_reason) < MIN_OVERRIDE_REASON_LEN:
        raise OverrideError(
            400,
            f"Override reason must be at least {MIN_OVERRIDE_REASON_LEN} characters.",
        )

    days = int(expires_in_days)
    if not MIN_EXPIRES_DAYS <= days <= MAX_EXPIRES_DAYS:
        raise OverrideError(
            400,
            f"expires_in_days must be between {MIN_EXPIRES_DAYS} and {MAX_EXPIRES_DAYS}.",
        )

    original_score = int(case.risk_score)
    if has_band:
        band_key = str(new_band).strip().upper()
        if band_key not in BAND_TO_DEFAULT_SCORE:
            raise OverrideError(400, "new_band must be HIGH, MEDIUM, or LOW.")
        target_score = BAND_TO_DEFAULT_SCORE[band_key]
    else:
        target_score = int(new_score)  # type: ignore[arg-type]
        if not 0 <= target_score <= 100:
            raise OverrideError(400, "new_score must be between 0 and 100.")

    delta = target_score - original_score
    if manager.role == UserRole.L2_MANAGER and abs(delta) > L2_MAX_OVERRIDE_DELTA:
        raise OverrideError(
            403,
            (
                f"L2 Managers can override a score by at most {L2_MAX_OVERRIDE_DELTA} points "
                f"(computed: {original_score}, requested: {target_score})."
            ),
        )

    current = _as_utc(now) or utc_now()
    expire_stale_score_overrides(session, now=current, commit=False)

    # Keep at most one active override per case so ordering stays deterministic.
    prior_active = (
        session.query(CaseScoreOverride)
        .filter(
            CaseScoreOverride.case_id == case.id,
            CaseScoreOverride.revoked_at.is_(None),
            CaseScoreOverride.expires_at > current,
        )
        .all()
    )
    for old in prior_active:
        old.revoked_at = current
        old.revoked_by = manager.id
        session.flush()
        log_action(
            session,
            action="SCORE_OVERRIDE_REVOKED",
            entity_type="case_score_override",
            entity_id=str(old.id),
            actor_id=manager.id,
            actor_role=manager.role.value,
            details={
                "override_id": old.id,
                "case_id": case.id,
                "original_score": old.original_score,
                "override_score": old.override_score,
            },
        )

    row = CaseScoreOverride(
        case_id=case.id,
        original_score=original_score,
        override_score=target_score,
        reason=clean_reason,
        created_by=manager.id,
        created_at=current,
        expires_at=current + timedelta(days=days),
    )
    session.add(row)
    session.flush()

    # Audit carries IDs and numbers only (never borrower PII or freeform reason text).
    log_action(
        session,
        action="SCORE_OVERRIDDEN",
        entity_type="case_score_override",
        entity_id=str(row.id),
        actor_id=manager.id,
        actor_role=manager.role.value,
        details={
            "override_id": row.id,
            "case_id": case.id,
            "original_score": original_score,
            "override_score": target_score,
            "delta": delta,
            "expires_in_days": days,
        },
    )
    session.commit()
    session.refresh(row)
    return serialize_override(row, users_by_id={manager.id: manager}, now=current) or {}


def revoke_score_override(
    session: Session,
    *,
    case: Case,
    manager: User,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Revoke the active override for a case so the computed score immediately governs again."""
    if manager.role not in (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE):
        raise OverrideError(403, "Only managers and executives can revoke score overrides.")
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise OverrideError(409, f"Cannot modify score override on a {case.status.value} case.")

    current = _as_utc(now) or utc_now()
    expire_stale_score_overrides(session, now=current, commit=False)
    active = get_active_override_for_case(session, case.id, now=current)
    if active is None:
        session.commit()
        raise OverrideError(404, "No active score override found for this case.")

    active.revoked_at = current
    active.revoked_by = manager.id
    session.flush()

    log_action(
        session,
        action="SCORE_OVERRIDE_REVOKED",
        entity_type="case_score_override",
        entity_id=str(active.id),
        actor_id=manager.id,
        actor_role=manager.role.value,
        details={
            "override_id": active.id,
            "case_id": case.id,
            "original_score": active.original_score,
            "override_score": active.override_score,
        },
    )
    session.commit()
    session.refresh(active)
    users = load_users_for_overrides(session, [active])
    return serialize_override(active, users_by_id=users, now=current) or {}
