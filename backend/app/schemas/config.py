"""Pydantic schemas for Module 8A whitelisted config settings and default reclassification."""

from __future__ import annotations

import re

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, StrictInt, field_validator

HH_MM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _validate_hh_mm(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string in HH:MM format (00:00-23:59).")
    cleaned = value.strip()
    if not HH_MM_RE.match(cleaned):
        raise ValueError(f"{field_name} must match 24-hour HH:MM format (00:00-23:59).")
    return cleaned


class ConfigSettingsResponse(BaseModel):
    """Whitelisted operational config values plus runtime environment flag."""

    field_score_threshold: int
    max_cases_per_agent: int
    default_missed_emis: int
    quiet_hours_start: str
    quiet_hours_end: str
    max_contacts_per_week: int
    promise_max_days: int
    promise_grace_hours: int
    payment_link_ttl_hours: int
    learning_min_cases: int = 20
    learning_retention_days: int = 365
    cost_per_visit: Decimal
    cost_per_nudge: Decimal
    cost_per_call: Decimal
    route_max_stops: int = 25
    route_risk_weight: Decimal = Decimal("1.0")
    route_distance_weight: Decimal = Decimal("1.0")
    is_production: bool


def _validate_cost(value: Decimal | int | float | None, field_name: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a number between 0 and 100000.")
    dec = Decimal(str(value))
    if not dec.is_finite() or dec < 0 or dec > Decimal("100000"):
        raise ValueError(f"{field_name} must be between 0 and 100000.")
    return dec.quantize(Decimal("0.01"))


def _validate_route_weight(value: Decimal | int | float | None, field_name: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a number between 0 and 10.")
    dec = Decimal(str(value))
    if not dec.is_finite() or dec < 0 or dec > Decimal("10"):
        raise ValueError(f"{field_name} must be between 0 and 10.")
    return dec.quantize(Decimal("0.01"))


class ConfigSettingsUpdateRequest(BaseModel):
    """Strict whitelisted payload for PUT /config/settings (rejects unknown keys)."""

    model_config = ConfigDict(extra="forbid")

    field_score_threshold: StrictInt | None = None
    max_cases_per_agent: StrictInt | None = None
    default_missed_emis: StrictInt | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    max_contacts_per_week: StrictInt | None = None
    promise_max_days: StrictInt | None = None
    promise_grace_hours: StrictInt | None = None
    payment_link_ttl_hours: StrictInt | None = None
    learning_min_cases: StrictInt | None = None
    learning_retention_days: StrictInt | None = None
    cost_per_visit: Decimal | int | float | None = None
    cost_per_nudge: Decimal | int | float | None = None
    cost_per_call: Decimal | int | float | None = None
    route_max_stops: StrictInt | None = None
    route_risk_weight: Decimal | int | float | None = None
    route_distance_weight: Decimal | int | float | None = None

    @field_validator("field_score_threshold")
    @classmethod
    def _validate_field_score_threshold(cls, value: int | None) -> int | None:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("field_score_threshold must be between 0 and 100.")
        return value

    @field_validator("max_cases_per_agent")
    @classmethod
    def _validate_max_cases_per_agent(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 200:
            raise ValueError("max_cases_per_agent must be between 1 and 200.")
        return value

    @field_validator("default_missed_emis")
    @classmethod
    def _validate_default_missed_emis(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 12:
            raise ValueError("default_missed_emis must be between 1 and 12.")
        return value

    @field_validator("quiet_hours_start")
    @classmethod
    def _validate_quiet_start(cls, value: str | None) -> str | None:
        return _validate_hh_mm(value, "quiet_hours_start")

    @field_validator("quiet_hours_end")
    @classmethod
    def _validate_quiet_end(cls, value: str | None) -> str | None:
        return _validate_hh_mm(value, "quiet_hours_end")

    @field_validator("max_contacts_per_week")
    @classmethod
    def _validate_max_contacts_per_week(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 21:
            raise ValueError("max_contacts_per_week must be between 1 and 21.")
        return value

    @field_validator("promise_max_days")
    @classmethod
    def _validate_promise_max_days(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 60:
            raise ValueError("promise_max_days must be between 1 and 60.")
        return value

    @field_validator("promise_grace_hours")
    @classmethod
    def _validate_promise_grace_hours(cls, value: int | None) -> int | None:
        if value is not None and not 0 <= value <= 168:
            raise ValueError("promise_grace_hours must be between 0 and 168.")
        return value

    @field_validator("payment_link_ttl_hours")
    @classmethod
    def _validate_payment_link_ttl_hours(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 720:
            raise ValueError("payment_link_ttl_hours must be between 1 and 720.")
        return value

    @field_validator("learning_min_cases")
    @classmethod
    def _validate_learning_min_cases(cls, value: int | None) -> int | None:
        if value is not None and not 5 <= value <= 500:
            raise ValueError("learning_min_cases must be between 5 and 500.")
        return value

    @field_validator("learning_retention_days")
    @classmethod
    def _validate_learning_retention_days(cls, value: int | None) -> int | None:
        if value is not None and not 30 <= value <= 3650:
            raise ValueError("learning_retention_days must be between 30 and 3650.")
        return value

    @field_validator("cost_per_visit", mode="before")
    @classmethod
    def _validate_cost_per_visit(cls, value) -> Decimal | None:
        return _validate_cost(value, "cost_per_visit")

    @field_validator("cost_per_nudge", mode="before")
    @classmethod
    def _validate_cost_per_nudge(cls, value) -> Decimal | None:
        return _validate_cost(value, "cost_per_nudge")

    @field_validator("cost_per_call", mode="before")
    @classmethod
    def _validate_cost_per_call(cls, value) -> Decimal | None:
        return _validate_cost(value, "cost_per_call")

    @field_validator("route_max_stops")
    @classmethod
    def _validate_route_max_stops(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 100:
            raise ValueError("route_max_stops must be between 1 and 100.")
        return value

    @field_validator("route_risk_weight", mode="before")
    @classmethod
    def _validate_route_risk_weight(cls, value) -> Decimal | None:
        return _validate_route_weight(value, "route_risk_weight")

    @field_validator("route_distance_weight", mode="before")
    @classmethod
    def _validate_route_distance_weight(cls, value) -> Decimal | None:
        return _validate_route_weight(value, "route_distance_weight")


class ReclassifyResponse(BaseModel):
    """Summary returned by POST /config/reclassify."""

    threshold: int
    evaluated: int
    changed: int
    marked_default: int
    cleared_default: int
