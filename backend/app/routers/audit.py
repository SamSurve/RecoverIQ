"""Read-only hash-chained audit trail routes (Module 9A)."""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, time, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db, utc_now
from app.core.security import get_visible_user_ids, require_roles
from app.models.enums import UserRole
from app.models.governance import AuditLog
from app.models.users import User
from app.services.audit import sanitize_details, verify_audit_chain

router = APIRouter(prefix="/audit", tags=["audit"])

AUDIT_READ_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
AUDIT_ADMIN_ROLES = (UserRole.L1_MANAGER, UserRole.EXECUTIVE)


class AuditLogItem(BaseModel):
    """Single read-only audit trail entry (never contains borrower PII)."""

    id: int
    created_at: datetime
    actor_id: int | None = None
    actor_name: str | None = None
    actor_role: str | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    details: dict[str, Any] | None = None


class AuditListResponse(BaseModel):
    """Paginated read-only audit log response."""

    items: list[AuditLogItem]
    total: int
    page: int
    page_size: int


class AuditVerifyResponse(BaseModel):
    """Result of recomputing the SHA-256 hash chain across audit_logs."""

    ok: bool
    total_rows_checked: int
    first_broken_row_id: int | None = None
    checked_at: datetime


def _csv_safe(value: Any) -> str:
    text_val = "" if value is None else str(value)
    if text_val and text_val[0] in ("=", "+", "-", "@"):
        return "'" + text_val
    return text_val


def _build_audit_query(
    db: Session,
    *,
    current_user: User,
    action: str | None,
    actor: str | None,
    actor_id: int | None,
    entity_type: str | None,
    entity_id: str | None,
    date_from: date | None,
    date_to: date | None,
):
    query = db.query(AuditLog)

    if current_user.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(db, current_user)
        if not visible_ids:
            query = query.filter(AuditLog.id == -1)
        else:
            query = query.filter(AuditLog.actor_id.in_(visible_ids))

    if action and action.strip():
        query = query.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if actor_id is not None:
        query = query.filter(AuditLog.actor_id == actor_id)
    if actor and actor.strip():
        term = actor.strip()
        matching_ids = [
            row[0]
            for row in db.query(User.id)
            .filter(or_(User.username.ilike(f"%{term}%"), User.full_name.ilike(f"%{term}%")))
            .all()
        ]
        if term.isdigit():
            matching_ids.append(int(term))
        if matching_ids:
            query = query.filter(AuditLog.actor_id.in_(matching_ids))
        else:
            query = query.filter(AuditLog.id == -1)
    if entity_type and entity_type.strip():
        query = query.filter(AuditLog.entity_type == entity_type.strip().upper())
    if entity_id and entity_id.strip():
        query = query.filter(AuditLog.entity_id == entity_id.strip())
    if date_from is not None:
        start_dt = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        query = query.filter(AuditLog.created_at >= start_dt)
    if date_to is not None:
        end_dt = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        query = query.filter(AuditLog.created_at <= end_dt)

    return query


def _actor_name_map(db: Session, rows: list[AuditLog]) -> dict[int, str]:
    actor_ids = {row.actor_id for row in rows if row.actor_id is not None}
    if not actor_ids:
        return {}
    users = db.query(User.id, User.full_name).filter(User.id.in_(actor_ids)).all()
    return {int(uid): str(full_name) for uid, full_name in users}


@router.get("", response_model=AuditListResponse)
def list_audit_logs(
    action: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    actor_id: int | None = Query(default=None, ge=1),
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(require_roles(*AUDIT_READ_ROLES)),
    db: Session = Depends(get_db),
) -> AuditListResponse:
    """List role-scoped, newest-first audit rows with optional filters (read-only)."""
    query = _build_audit_query(
        db,
        current_user=current_user,
        action=action,
        actor=actor,
        actor_id=actor_id,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
    )
    total = query.count()
    rows = (
        query.order_by(AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    names = _actor_name_map(db, rows)
    items = [
        AuditLogItem(
            id=row.id,
            created_at=row.created_at,
            actor_id=row.actor_id,
            actor_name=names.get(row.actor_id) if row.actor_id is not None else "System",
            actor_role=row.actor_role,
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            details=sanitize_details(row.details) if row.details is not None else None,
        )
        for row in rows
    ]
    return AuditListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/verify", response_model=AuditVerifyResponse)
def verify_audit_log_chain(
    _current_user: User = Depends(require_roles(*AUDIT_ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> AuditVerifyResponse:
    """Recompute SHA-256 hash chain links across all audit_logs rows (L1 Manager / Executive)."""
    total_rows = db.query(AuditLog).count()
    ok, first_broken_id = verify_audit_chain(db)
    return AuditVerifyResponse(
        ok=ok,
        total_rows_checked=total_rows,
        first_broken_row_id=first_broken_id,
        checked_at=utc_now(),
    )


@router.get("/export.csv")
def export_audit_csv(
    action: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    actor_id: int | None = Query(default=None, ge=1),
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    current_user: User = Depends(require_roles(*AUDIT_ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Export filtered audit trail rows as CSV without personal data."""
    query = _build_audit_query(
        db,
        current_user=current_user,
        action=action,
        actor=actor,
        actor_id=actor_id,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
    )
    rows = query.order_by(AuditLog.id.desc()).all()
    names = _actor_name_map(db, rows)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["id", "created_at", "actor_id", "actor_name", "actor_role", "action", "entity_type", "entity_id", "details"]
    )
    for row in rows:
        safe_details = sanitize_details(row.details) if row.details is not None else {}
        writer.writerow(
            [
                row.id,
                row.created_at.isoformat() if row.created_at else "",
                row.actor_id if row.actor_id is not None else "",
                _csv_safe(names.get(row.actor_id) if row.actor_id is not None else "System"),
                _csv_safe(row.actor_role or ""),
                _csv_safe(row.action),
                _csv_safe(row.entity_type),
                _csv_safe(row.entity_id or ""),
                _csv_safe(json.dumps(safe_details, sort_keys=True) if safe_details else ""),
            ]
        )

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit-trail.csv"'},
    )
