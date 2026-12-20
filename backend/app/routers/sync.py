"""Module 5B offline sync batch route (AGENT only)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.enums import UserRole
from app.models.users import User
from app.schemas.sync import SyncBatchRequest, SyncBatchResponse
from app.services.sync import MAX_SYNC_BODY_BYTES, process_sync_batch

router = APIRouter()


@router.post("/sync/batch", response_model=SyncBatchResponse, tags=["sync"])
async def sync_batch(
    request: Request,
    response: Response,
    current_user: User = Depends(require_roles(UserRole.AGENT)),
    db: Session = Depends(get_db),
) -> SyncBatchResponse:
    """Apply up to 50 queued offline agent actions idempotently with per-action results."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_SYNC_BODY_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Sync batch payload exceeds the 256 KB limit.",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header.",
            )

    raw_body = await request.body()
    if len(raw_body) > MAX_SYNC_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Sync batch payload exceeds the 256 KB limit.",
        )

    def _reject_non_finite(token: str) -> None:
        raise ValueError(f"Non-finite JSON constant '{token}' is not allowed.")

    try:
        parsed = json.loads(raw_body.decode("utf-8"), parse_constant=_reject_non_finite)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request body must be valid UTF-8 JSON.",
        ) from exc

    if not isinstance(parsed, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Request body must be a JSON object with an 'actions' list.",
        )

    try:
        envelope = SyncBatchRequest.model_validate(parsed)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=[
                {"loc": err.get("loc"), "msg": err.get("msg"), "type": err.get("type")}
                for err in exc.errors()
            ],
        ) from exc

    summary = process_sync_batch(db, agent=current_user, actions=envelope.actions)
    response.headers["Cache-Control"] = "no-store"
    return SyncBatchResponse(**summary)
