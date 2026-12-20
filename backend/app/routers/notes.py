"""Module 10 routes for encrypted borrower notes and manager sentiment overrides."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.cases import Case
from app.models.engagement import BorrowerNote
from app.models.enums import UserRole
from app.models.users import User
from app.routers.cases import can_view_case
from app.schemas.notes import (
    BorrowerNoteCreateRequest,
    BorrowerNoteItem,
    BorrowerNoteListResponse,
    SentimentOverrideRequest,
)
from app.services.notes import (
    NoteError,
    create_borrower_note,
    list_case_notes,
    override_note_sentiment,
)

router = APIRouter()

MANAGER_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.post(
    "/cases/{case_id}/notes",
    response_model=BorrowerNoteItem,
    status_code=status.HTTP_201_CREATED,
    tags=["notes"],
)
def capture_borrower_note(
    case_id: int,
    payload: BorrowerNoteCreateRequest,
    response: Response,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> BorrowerNoteItem:
    """Capture a typed or browser-transcribed borrower note (AGENT only, own case)."""
    try:
        saved = create_borrower_note(
            db,
            case_id=case_id,
            agent=current_user,
            text=payload.text,
            language=payload.language,
            source=payload.source,
            reason_code=payload.reason_code,
            stated_promise_date=payload.stated_promise_date,
            client_action_id=payload.client_action_id,
            captured_at=payload.captured_at,
        )
    except NoteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if saved.get("duplicate"):
        response.status_code = status.HTTP_200_OK
    response.headers["Cache-Control"] = "no-store"
    return BorrowerNoteItem(**saved)


@router.get(
    "/cases/{case_id}/notes",
    response_model=BorrowerNoteListResponse,
    tags=["notes"],
)
def read_case_notes(
    case_id: int,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BorrowerNoteListResponse:
    """Return borrower notes for a visible case (assigned agent or managers in scope)."""
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view borrower notes for this case.",
        )
    response.headers["Cache-Control"] = "no-store"
    return BorrowerNoteListResponse(**list_case_notes(db, case_id=case_id))


@router.post(
    "/notes/{note_id}/sentiment-override",
    response_model=BorrowerNoteItem,
    tags=["notes"],
)
def override_borrower_note_sentiment(
    note_id: int,
    payload: SentimentOverrideRequest,
    response: Response,
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
) -> BorrowerNoteItem:
    """Override a note's sentiment label with an audited reason while keeping the original value."""
    note = (
        db.query(BorrowerNote)
        .options(joinedload(BorrowerNote.agent))
        .filter(BorrowerNote.id == note_id)
        .first()
    )
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
    case = db.get(Case, note.case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if not can_view_case(db, current_user, case):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to modify sentiment for this case.",
        )
    saved = override_note_sentiment(
        db,
        note=note,
        manager=current_user,
        new_sentiment=payload.sentiment,
        reason=payload.reason,
    )
    response.headers["Cache-Control"] = "no-store"
    return BorrowerNoteItem(**saved)
