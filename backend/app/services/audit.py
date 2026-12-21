"""Hash-chained audit logging service for RecoverIQ compliance trails."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.core.locks import acquire_audit_chain_lock
from app.models.governance import AuditLog

_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "jwt",
    "api_key",
    "credential",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def sanitize_details(value: Any) -> Any:
    """Recursively strip or redact secret-bearing fields before persisting audit JSON."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if _is_sensitive_key(str(key)):
                cleaned[str(key)] = "[REDACTED]"
            else:
                cleaned[str(key)] = sanitize_details(item)
        return cleaned
    if isinstance(value, list):
        return [sanitize_details(item) for item in value]
    return value


def _normalize_timestamp(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def compute_audit_hash(
    *,
    prev_hash: str | None,
    actor_id: int | None,
    actor_role: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    details: dict[str, Any] | None,
    created_at: datetime,
) -> str:
    """Compute SHA-256 over prev_hash plus canonicalized audit event payload."""
    payload = {
        "prev_hash": prev_hash,
        "actor_id": actor_id,
        "actor_role": actor_role,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "details": details,
        "created_at": _normalize_timestamp(created_at),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def log_action(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    actor_id: int | None = None,
    actor_role: str | None = None,
    details: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> AuditLog:
    """Append a hash-chained AuditLog entry serialized across threads and instances."""
    acquire_audit_chain_lock(db)
    last_entry = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    prev_hash = last_entry.hash if last_entry is not None else None
    timestamp = created_at or utc_now()
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    else:
        timestamp = timestamp.astimezone(timezone.utc)

    safe_details = sanitize_details(details) if details is not None else None
    entry_hash = compute_audit_hash(
        prev_hash=prev_hash,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=safe_details,
        created_at=timestamp,
    )
    entry = AuditLog(
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=safe_details,
        created_at=timestamp,
        prev_hash=prev_hash,
        hash=entry_hash,
    )
    db.add(entry)
    db.flush()
    return entry


def verify_audit_chain(db: Session) -> tuple[bool, int | None]:
    """Verify hash-chain links and recomputed SHA-256 digests across all audit_logs rows."""
    rows = db.query(AuditLog).order_by(AuditLog.id.asc()).all()
    expected_prev: str | None = None
    for row in rows:
        if row.prev_hash != expected_prev:
            return False, row.id
        recomputed = compute_audit_hash(
            prev_hash=row.prev_hash,
            actor_id=row.actor_id,
            actor_role=row.actor_role,
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            details=row.details,
            created_at=row.created_at,
        )
        if row.hash != recomputed:
            return False, row.id
        expected_prev = row.hash
    return True, None
