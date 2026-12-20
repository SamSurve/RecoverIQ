"""Service layer for Module 5B safe offline sync batch processing.

Reuses existing online services (record_visit, record_call, create_borrower_note,
create_promise) so validation, ownership checks, settlement guards, and audit logs
stay identical. Offline sync can never mark a case PAID or CLOSED.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.users import User
from app.schemas.agent_actions import CallCreateRequest, VisitCreateRequest
from app.schemas.notes import BorrowerNoteCreateRequest
from app.schemas.promises import PromiseCreateRequest
from app.services.agent_actions import AgentActionError, record_call, record_visit
from app.services.audit import log_action
from app.services.notes import NoteError, create_borrower_note
from app.services.promises import PromiseError, create_promise
from app.utils.offline import normalize_client_action_id, normalize_utc

logger = logging.getLogger("recoveriq.sync")
# Serialize in-process SYNC_BATCH_APPLIED audit appends to avoid hash-chain forks/collisions.
# Multi-instance deployments should coordinate audit appends via DB lock/advisory lock.
_SYNC_AUDIT_LOCK = threading.Lock()

MAX_SYNC_BODY_BYTES = 256 * 1024
ALLOWED_ACTION_KEYS = frozenset({"client_action_id", "type", "case_id", "payload", "captured_at"})
ALLOWED_PAYLOAD_KEYS: dict[str, frozenset[str]] = {
    "VISIT": frozenset({"latitude", "longitude", "outcome", "notes"}),
    "CALL": frozenset({"outcome", "notes"}),
    "NOTE": frozenset({"text", "language", "source", "reason_code", "stated_promise_date"}),
    "PROMISE": frozenset({"promised_date", "promised_amount", "note"}),
}


def _safe_echo_id(raw_value: Any) -> str:
    if isinstance(raw_value, str):
        return raw_value.strip()[:64]
    return ""


def _parse_case_id(raw_value: Any) -> int:
    if isinstance(raw_value, bool) or not isinstance(raw_value, int) or raw_value < 1:
        raise ValueError("case_id must be a positive integer.")
    return raw_value


def _parse_captured_at(raw_value: Any) -> datetime | None:
    if raw_value is None:
        return None
    if not isinstance(raw_value, str):
        raise ValueError("captured_at must be an ISO-8601 timestamp string.")
    stripped = raw_value.strip()
    if not stripped:
        return None
    if len(stripped) > 64:
        raise ValueError("captured_at is too long.")
    candidate = f"{stripped[:-1]}+00:00" if stripped.endswith("Z") else stripped
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ValueError("captured_at must be a valid ISO-8601 timestamp.") from exc
    return normalize_utc(parsed)


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors()[:3]:
        loc = ".".join(str(part) for part in err.get("loc", ()) if part != "__root__")
        msg = str(err.get("msg") or "Invalid value.")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts) or "Invalid action payload."


def _rejected(
    *,
    client_action_id: str,
    action_type: str | None,
    case_id: int | None,
    captured_at: datetime | None,
    reason: str,
) -> dict[str, Any]:
    return {
        "client_action_id": client_action_id,
        "type": action_type,
        "case_id": case_id,
        "status": "REJECTED",
        "entity_id": None,
        "server_time": None,
        "captured_at": captured_at,
        "recorded_offline": False,
        "case_status": None,
        "reason": reason,
    }


def _extract_server_time(action_type: str, result: dict[str, Any]) -> datetime | None:
    if action_type == "VISIT":
        return result.get("checkin_time")
    if action_type == "CALL":
        return result.get("sent_at")
    return result.get("created_at")


def _extract_case_status(result: dict[str, Any]) -> str | None:
    raw = result.get("case_status")
    if raw is None:
        return None
    return raw.value if hasattr(raw, "value") else str(raw)


def _process_single_action(session: Session, *, agent: User, raw_action: Any) -> dict[str, Any]:
    if not isinstance(raw_action, dict):
        return _rejected(
            client_action_id="",
            action_type=None,
            case_id=None,
            captured_at=None,
            reason="Each action must be a JSON object.",
        )

    raw_id = raw_action.get("client_action_id")
    echo_id = _safe_echo_id(raw_id)
    raw_type = raw_action.get("type")
    action_type = raw_type.strip().upper() if isinstance(raw_type, str) and raw_type.strip() else None

    extra_keys = sorted(set(raw_action.keys()) - ALLOWED_ACTION_KEYS)
    if extra_keys:
        return _rejected(
            client_action_id=echo_id,
            action_type=action_type,
            case_id=None,
            captured_at=None,
            reason=f"Unexpected fields in sync action: {', '.join(extra_keys[:5])}.",
        )

    try:
        client_action_id = normalize_client_action_id(raw_id)
    except ValueError as exc:
        return _rejected(
            client_action_id=echo_id,
            action_type=action_type,
            case_id=None,
            captured_at=None,
            reason=str(exc),
        )
    if not client_action_id:
        return _rejected(
            client_action_id="",
            action_type=action_type,
            case_id=None,
            captured_at=None,
            reason="client_action_id is required.",
        )

    if action_type not in ALLOWED_PAYLOAD_KEYS:
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=None,
            captured_at=None,
            reason="Action type is not allowed offline. Only VISIT, CALL, NOTE, and PROMISE can sync.",
        )

    try:
        case_id = _parse_case_id(raw_action.get("case_id"))
    except ValueError as exc:
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=None,
            captured_at=None,
            reason=str(exc),
        )

    try:
        captured_at = _parse_captured_at(raw_action.get("captured_at"))
    except ValueError as exc:
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=case_id,
            captured_at=None,
            reason=str(exc),
        )

    payload = raw_action.get("payload")
    if not isinstance(payload, dict):
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=case_id,
            captured_at=captured_at,
            reason="payload must be a JSON object.",
        )

    disallowed_payload_keys = sorted(set(payload.keys()) - ALLOWED_PAYLOAD_KEYS[action_type])
    if disallowed_payload_keys:
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=case_id,
            captured_at=captured_at,
            reason=f"Unexpected fields in payload: {', '.join(disallowed_payload_keys[:5])}.",
        )

    merged = {
        **payload,
        "client_action_id": client_action_id,
        "captured_at": captured_at,
    }

    try:
        if action_type == "VISIT":
            req = VisitCreateRequest.model_validate(merged)
            result = record_visit(
                session,
                case_id=case_id,
                agent=agent,
                latitude=req.latitude,
                longitude=req.longitude,
                outcome=req.outcome,
                notes=req.notes,
                client_action_id=req.client_action_id,
                captured_at=req.captured_at,
            )
        elif action_type == "CALL":
            req = CallCreateRequest.model_validate(merged)
            result = record_call(
                session,
                case_id=case_id,
                agent=agent,
                outcome=req.outcome,
                notes=req.notes,
                client_action_id=req.client_action_id,
                captured_at=req.captured_at,
            )
        elif action_type == "NOTE":
            req = BorrowerNoteCreateRequest.model_validate(merged)
            result = create_borrower_note(
                session,
                case_id=case_id,
                agent=agent,
                text=req.text,
                language=req.language,
                source=req.source,
                reason_code=req.reason_code,
                stated_promise_date=req.stated_promise_date,
                client_action_id=req.client_action_id,
                captured_at=req.captured_at,
            )
        else:
            req = PromiseCreateRequest.model_validate(merged)
            result = create_promise(
                session,
                case_id=case_id,
                agent=agent,
                promised_date=req.promised_date,
                promised_amount=req.promised_amount,
                note=req.note,
                client_action_id=req.client_action_id,
                captured_at=req.captured_at,
            )
    except ValidationError as exc:
        session.rollback()
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=case_id,
            captured_at=captured_at,
            reason=_format_validation_error(exc),
        )
    except (AgentActionError, NoteError, PromiseError) as exc:
        session.rollback()
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=case_id,
            captured_at=captured_at,
            reason=exc.message,
        )
    except Exception:
        session.rollback()
        # Never log raw payloads, borrower data, or note text.
        logger.exception("Unexpected error applying sync action type=%s", action_type)
        return _rejected(
            client_action_id=client_action_id,
            action_type=action_type,
            case_id=case_id,
            captured_at=captured_at,
            reason="Could not process action due to a server error.",
        )

    is_dup = bool(result.get("duplicate"))
    return {
        "client_action_id": client_action_id,
        "type": action_type,
        "case_id": case_id,
        "status": "DUPLICATE_IGNORED" if is_dup else "APPLIED",
        "entity_id": result.get("id"),
        "server_time": _extract_server_time(action_type, result),
        "captured_at": result.get("captured_at"),
        "recorded_offline": bool(result.get("recorded_offline")),
        "case_status": _extract_case_status(result),
        "reason": "Action already synced." if is_dup else None,
    }


def process_sync_batch(
    session: Session,
    *,
    agent: User,
    actions: list[Any],
) -> dict[str, Any]:
    """Process each queued offline action independently and write one counts-only audit event."""
    if agent.role != UserRole.AGENT:
        raise PermissionError("Only agents can sync offline batches.")

    results: list[dict[str, Any]] = []
    applied = 0
    duplicate_ignored = 0
    rejected = 0
    applied_by_type: dict[str, int] = {}

    for raw_action in actions:
        outcome = _process_single_action(session, agent=agent, raw_action=raw_action)
        results.append(outcome)
        status_value = outcome["status"]
        if status_value == "APPLIED":
            applied += 1
            act_type = outcome["type"] or "UNKNOWN"
            applied_by_type[act_type] = applied_by_type.get(act_type, 0) + 1
        elif status_value == "DUPLICATE_IGNORED":
            duplicate_ignored += 1
        else:
            rejected += 1

    with _SYNC_AUDIT_LOCK:
        log_action(
            session,
            action="SYNC_BATCH_APPLIED",
            entity_type="sync_batch",
            entity_id=None,
            actor_id=agent.id,
            actor_role=agent.role.value,
            details={
                "total": len(results),
                "applied": applied,
                "duplicate_ignored": duplicate_ignored,
                "rejected": rejected,
                "applied_by_type": applied_by_type,
            },
        )
        session.commit()

    return {
        "total": len(results),
        "applied": applied,
        "duplicate_ignored": duplicate_ignored,
        "rejected": rejected,
        "results": results,
    }
