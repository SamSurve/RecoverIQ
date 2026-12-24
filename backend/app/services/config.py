"""Services for whitelisted config settings updates and default reclassification."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.database import utc_now
from app.models.cases import Case
from app.models.governance import DEFAULT_CONFIG_SETTINGS, ConfigSetting
from app.models.users import User
from app.services.audit import log_action

INT_SETTING_KEYS: tuple[str, ...] = (
    "field_score_threshold",
    "max_cases_per_agent",
    "default_missed_emis",
    "max_contacts_per_week",
    "promise_max_days",
    "promise_grace_hours",
    "payment_link_ttl_hours",
    "learning_min_cases",
    "learning_retention_days",
    "route_max_stops",
)

STR_SETTING_KEYS: tuple[str, ...] = (
    "quiet_hours_start",
    "quiet_hours_end",
)

DECIMAL_SETTING_KEYS: tuple[str, ...] = (
    "cost_per_visit",
    "cost_per_nudge",
    "cost_per_call",
    "route_risk_weight",
    "route_distance_weight",
)

EDITABLE_SETTING_KEYS: tuple[str, ...] = INT_SETTING_KEYS + STR_SETTING_KEYS + DECIMAL_SETTING_KEYS


class ConfigServiceError(ValueError):
    """Domain error carrying an HTTP status code for config endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _read_config_map(session: Session) -> dict[str, str]:
    rows = (
        session.query(ConfigSetting.key, ConfigSetting.value)
        .filter(ConfigSetting.key.in_(EDITABLE_SETTING_KEYS))
        .all()
    )
    return {str(key): str(val) for key, val in rows}


def _read_int(raw_map: dict[str, str], key: str) -> int:
    fallback = int(DEFAULT_CONFIG_SETTINGS[key])
    raw = raw_map.get(key)
    if raw is None:
        return fallback
    try:
        return int(raw.strip())
    except ValueError:
        return fallback


def _read_str(raw_map: dict[str, str], key: str) -> str:
    fallback = DEFAULT_CONFIG_SETTINGS[key]
    raw = (raw_map.get(key) or "").strip()
    return raw or fallback


def _read_decimal(raw_map: dict[str, str], key: str) -> Decimal:
    fallback = Decimal(DEFAULT_CONFIG_SETTINGS[key])
    raw = (raw_map.get(key) or "").strip()
    if not raw:
        return fallback
    try:
        return Decimal(raw)
    except InvalidOperation:
        return fallback


def get_editable_settings(session: Session, *, settings: Settings) -> dict[str, Any]:
    """Return the whitelisted editable settings and runtime is_production flag."""
    raw_map = _read_config_map(session)
    result: dict[str, Any] = {}
    for key in INT_SETTING_KEYS:
        result[key] = _read_int(raw_map, key)
    for key in STR_SETTING_KEYS:
        result[key] = _read_str(raw_map, key)
    for key in DECIMAL_SETTING_KEYS:
        result[key] = _read_decimal(raw_map, key)
    result["is_production"] = settings.is_production
    return result


def update_editable_settings(
    session: Session,
    *,
    updates: dict[str, Any],
    actor: User,
    settings: Settings,
) -> dict[str, Any]:
    """Persist validated config updates and append PII-free CONFIG_CHANGED audit entries."""
    clean_updates = {k: v for k, v in updates.items() if v is not None}
    if not clean_updates:
        raise ConfigServiceError(400, "Provide at least one setting to update.")

    unknown_keys = sorted(set(clean_updates) - set(EDITABLE_SETTING_KEYS))
    if unknown_keys:
        raise ConfigServiceError(400, f"Unknown setting key(s): {', '.join(unknown_keys)}.")

    existing_rows = {
        row.key: row
        for row in session.query(ConfigSetting)
        .filter(ConfigSetting.key.in_(list(clean_updates.keys())))
        .all()
    }

    changed_any = False
    for key, raw_new in clean_updates.items():
        new_value = str(raw_new)
        row = existing_rows.get(key)
        old_value = row.value if row is not None else DEFAULT_CONFIG_SETTINGS.get(key)
        if row is None:
            session.add(ConfigSetting(key=key, value=new_value))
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
            changed_any = True
        elif row.value != new_value:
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
            changed_any = True

    if changed_any:
        session.commit()
    return get_editable_settings(session, settings=settings)


def reclassify_default_cases(session: Session, *, actor: User) -> dict[str, int]:
    """Re-evaluate cases.is_default for all cases using config default_missed_emis."""
    raw_map = _read_config_map(session)
    threshold = max(1, _read_int(raw_map, "default_missed_emis"))
    cases = session.query(Case).options(joinedload(Case.account)).all()

    now = utc_now()
    evaluated = len(cases)
    changed = 0
    marked_default = 0
    cleared_default = 0

    for case in cases:
        should_default = int(case.account.missed_emis) >= threshold
        if bool(case.is_default) != should_default:
            case.is_default = should_default
            case.updated_at = now
            changed += 1
            if should_default:
                marked_default += 1
            else:
                cleared_default += 1

    session.flush()
    log_action(
        session,
        action="DEFAULTS_RECLASSIFIED",
        entity_type="config_setting",
        entity_id="default_missed_emis",
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "threshold": threshold,
            "evaluated": evaluated,
            "changed": changed,
            "marked_default": marked_default,
            "cleared_default": cleared_default,
        },
    )
    session.commit()
    return {
        "threshold": threshold,
        "evaluated": evaluated,
        "changed": changed,
        "marked_default": marked_default,
        "cleared_default": cleared_default,
    }
