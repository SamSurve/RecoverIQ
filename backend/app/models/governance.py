"""ORM models for hash-chained audit logs, revoked tokens, and config settings."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime, utc_now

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
