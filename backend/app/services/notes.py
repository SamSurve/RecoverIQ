"""Services for encrypted borrower note capture, scoped retrieval, and sentiment override."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.database import utc_now
from app.models.cases import Case
from app.models.engagement import BorrowerNote
from app.models.enums import NoteReasonCode, NoteSentiment, NoteSource
from app.models.users import User
from app.services.audit import log_action
from app.services.sentiment import score_text_sentiment
from app.utils.offline import (
    find_existing_by_client_action_id,
    is_recorded_offline,
    normalize_client_action_id,
    normalize_utc,
)

_PHONE_SCRUB_RE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")
_EMAIL_SCRUB_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class NoteError(ValueError):
    """Domain error carrying an HTTP status code for borrower note routes."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _scrub_reason(text: str) -> str:
    cleaned = _PHONE_SCRUB_RE.sub("[REDACTED]", text.strip())
    return _EMAIL_SCRUB_RE.sub("[REDACTED]", cleaned)


def serialize_note(note: BorrowerNote, *, duplicate: bool = False) -> dict[str, Any]:
    """Serialize a BorrowerNote ORM row for authorized agent/manager responses."""
    agent_name = note.agent.full_name if note.agent else f"Agent #{note.agent_id}"
    return {
        "id": note.id,
        "case_id": note.case_id,
        "agent_id": note.agent_id,
        "agent_name": agent_name,
        "text": note.text,
        "language": note.language,
        "source": note.source,
        "reason_code": note.reason_code,
        "stated_promise_date": note.stated_promise_date,
        "sentiment": note.sentiment,
        "sentiment_score": note.sentiment_score,
        "sentiment_matches": list(note.sentiment_matches or []),
        "sentiment_original": note.sentiment_original,
        "sentiment_original_score": note.sentiment_original_score,
        "sentiment_override_reason": note.sentiment_override_reason,
        "sentiment_overridden_by": note.sentiment_overridden_by,
        "sentiment_overridden_at": note.sentiment_overridden_at,
        "created_at": note.created_at,
        "client_action_id": note.client_action_id,
        "captured_at": note.captured_at,
        "recorded_offline": is_recorded_offline(note.captured_at, note.created_at),
        "duplicate": duplicate,
    }


def create_borrower_note(
    session: Session,
    *,
    case_id: int,
    agent: User,
    text: str,
    language: str,
    source: NoteSource,
    reason_code: NoteReasonCode | None = None,
    stated_promise_date: date | None = None,
    client_action_id: str | None = None,
    captured_at: datetime | None = None,
) -> dict[str, Any]:
    """Store an encrypted note verbatim, score sentiment, and write a PII-free audit entry.

    Never creates a Promise and never marks a case PAID or CLOSED.
    """
    case = session.get(Case, case_id)
    if case is None:
        raise NoteError(404, "Case not found.")
    if case.assigned_agent_id != agent.id:
        raise NoteError(403, "You can only add borrower notes to cases assigned to you.")

    try:
        action_id = normalize_client_action_id(client_action_id)
    except ValueError as exc:
        raise NoteError(400, str(exc)) from exc
    captured_utc = normalize_utc(captured_at)

    if action_id:
        existing = find_existing_by_client_action_id(session, BorrowerNote, action_id)
        if existing is not None:
            if existing.case_id == case.id and existing.agent_id == agent.id:
                existing.agent = agent
                return serialize_note(existing, duplicate=True)
            raise NoteError(409, "This client_action_id is already used by another record.")

    now = utc_now()
    recorded_offline = is_recorded_offline(captured_utc, now)
    scored = score_text_sentiment(text, language=language, session=session)
    note = BorrowerNote(
        case_id=case.id,
        agent_id=agent.id,
        text=text,
        language=language,
        source=source,
        reason_code=reason_code.value if reason_code is not None else None,
        stated_promise_date=stated_promise_date,
        sentiment=scored["label"],
        sentiment_score=scored["score"],
        sentiment_matches=scored["matches"],
        created_at=now,
        client_action_id=action_id,
        captured_at=captured_utc,
    )
    session.add(note)

    try:
        session.flush()
        # Audit NEVER includes note text or matched substrings.
        log_action(
            session,
            action="NOTE_CAPTURED",
            entity_type="case",
            entity_id=str(case.id),
            actor_id=agent.id,
            actor_role=agent.role.value,
            details={
                "note_id": note.id,
                "case_id": case.id,
                "agent_id": agent.id,
                "language": note.language,
                "source": note.source.value,
                "sentiment": note.sentiment.value if note.sentiment else None,
                "recorded_offline": recorded_offline,
            },
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if action_id:
            existing = find_existing_by_client_action_id(session, BorrowerNote, action_id)
            if existing is not None:
                if existing.case_id == case.id and existing.agent_id == agent.id:
                    existing.agent = agent
                    return serialize_note(existing, duplicate=True)
                raise NoteError(
                    409, "This client_action_id is already used by another record."
                ) from exc
        raise

    session.refresh(note)
    note.agent = agent
    return serialize_note(note, duplicate=False)


def list_case_notes(session: Session, *, case_id: int) -> dict[str, Any]:
    """Return borrower notes for a case newest-first plus the latest sentiment summary."""
    rows = (
        session.query(BorrowerNote)
        .options(joinedload(BorrowerNote.agent))
        .filter(BorrowerNote.case_id == case_id)
        .order_by(BorrowerNote.created_at.desc(), BorrowerNote.id.desc())
        .all()
    )
    items = [serialize_note(row) for row in rows]
    latest = rows[0] if rows else None
    return {
        "case_id": case_id,
        "latest_sentiment": latest.sentiment if latest else None,
        "latest_sentiment_score": latest.sentiment_score if latest else None,
        "items": items,
    }


def override_note_sentiment(
    session: Session,
    *,
    note: BorrowerNote,
    manager: User,
    new_sentiment: NoteSentiment,
    reason: str,
) -> dict[str, Any]:
    """Allow an authorized manager to override a note's sentiment label while preserving the original."""
    if note.sentiment_original is None and note.sentiment is not None:
        note.sentiment_original = note.sentiment.value
        note.sentiment_original_score = note.sentiment_score

    previous_label = note.sentiment.value if note.sentiment else None
    scrubbed_reason = _scrub_reason(reason)

    note.sentiment = new_sentiment
    note.sentiment_override_reason = scrubbed_reason
    note.sentiment_overridden_by = manager.id
    note.sentiment_overridden_at = utc_now()
    session.flush()

    log_action(
        session,
        action="NOTE_SENTIMENT_OVERRIDDEN",
        entity_type="borrower_note",
        entity_id=str(note.id),
        actor_id=manager.id,
        actor_role=manager.role.value,
        details={
            "note_id": note.id,
            "case_id": note.case_id,
            "original_sentiment": note.sentiment_original,
            "previous_sentiment": previous_label,
            "new_sentiment": new_sentiment.value,
            "reason": scrubbed_reason,
        },
    )
    session.commit()
    session.refresh(note)
    return serialize_note(note)
