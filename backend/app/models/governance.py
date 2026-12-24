"""ORM models for hash-chained audit logs, revoked tokens, and config settings."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime, utc_now
from app.models.enums import SuggestionStatus

DEFAULT_CONFIG_SETTINGS: dict[str, str] = {
    "quiet_hours_start": "20:00",
    "quiet_hours_end": "08:00",
    "timezone": "Asia/Kolkata",
    "max_contacts_per_week": "3",
    "nudge_channels_order": "WHATSAPP,SMS,EMAIL",
    "payment_link_ttl_hours": "72",
    "default_missed_emis": "3",
    "field_score_threshold": "50",
    "max_cases_per_agent": "25",
    "dpd_buckets": "1-30,31-60,61-90,90+",
    "promise_max_days": "14",
    "promise_grace_hours": "24",
    "promise_check_minutes": "15",
    "location_retention_days": "7",
    # ILLUSTRATIVE ASSUMPTIONS (INR) for dashboard cost-per-recovery calculation.
    "cost_per_visit": "250",
    "cost_per_nudge": "2",
    "cost_per_call": "15",
    # Module 10 rule-based sentiment thresholds and group privacy floor.
    "sentiment_positive_threshold": "0.25",
    "sentiment_negative_threshold": "-0.25",
    "sentiment_min_notes": "3",
    # Module 9B transparent rule-weight tuning and retention settings.
    "scoring_model_version": "rules-v1",
    "scoring_weight_dpd": "35",
    "scoring_weight_missed_emis": "20",
    "scoring_weight_overdue_amount": "15",
    "scoring_weight_broken_promises": "15",
    "scoring_weight_days_since_last_payment": "15",
    "learning_min_cases": "20",
    "learning_retention_days": "365",
    # Module R suggested visit route settings (straight-line haversine distance only).
    "route_max_stops": "25",
    "route_risk_weight": "1.0",
    "route_distance_weight": "1.0",
}


class AuditLog(Base):
    """Append-only, hash-chained audit log entry recording who, what, and when."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    actor_role: Mapped[str | None] = mapped_column(String(40), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)


class RevokedToken(Base):
    """Revoked JWT token IDs (jti) so logout invalidates active tokens immediately."""

    __tablename__ = "revoked_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ConfigSetting(Base):
    """Key-value configuration row for configurable compliance and default rules."""

    __tablename__ = "config_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    value: Mapped[str] = mapped_column(String(255), nullable=False)


class ScoringSuggestion(Base):
    """Proposed rule-weight tuning adjustment awaiting manager approval or rejection."""

    __tablename__ = "scoring_suggestions"
    __table_args__ = (
        CheckConstraint("current_weight >= 0", name="ck_scoring_suggestions_current_non_neg"),
        CheckConstraint("proposed_weight >= 0", name="ck_scoring_suggestions_proposed_non_neg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    factor: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    current_weight: Mapped[float] = mapped_column(Float, nullable=False)
    proposed_weight: Mapped[float] = mapped_column(Float, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[SuggestionStatus] = mapped_column(
        Enum(
            SuggestionStatus,
            name="suggestion_status",
            native_enum=False,
            validate_strings=True,
            length=16,
        ),
        nullable=False,
        default=SuggestionStatus.PENDING,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
