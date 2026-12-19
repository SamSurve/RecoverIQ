"""Borrower dispute raising, role-scoped listing, and manager resolution service.

Invariant: NO dispute creation or resolution may ever mark a Case PAID or CLOSED.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import utc_now
from app.core.security import ROLE_HIERARCHY, get_visible_user_ids
from app.models.cases import Case
from app.models.engagement import Dispute, Visit
from app.models.enums import (
    CaseStatus,
    DisputeOutcome,
    DisputeReasonCode,
    DisputeStatus,
    UserRole,
)
from app.models.users import LoanAccount, User
from app.services.audit import log_action
from app.services.promises import resolve_escalation_manager
from app.utils.masking import mask_account, mask_phone


class DisputeError(ValueError):
    """Domain error carrying an HTTP status code for dispute endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _restore_active_status(session: Session, case: Case) -> CaseStatus:
    has_visit = session.query(Visit.id).filter(Visit.case_id == case.id).first() is not None
    return CaseStatus.IN_PROGRESS if has_visit else CaseStatus.ASSIGNED


def _serialize_dispute(dispute: Dispute, *, case: Case | None = None) -> dict[str, Any]:
    target_case = case or dispute.case
    account = target_case.account if target_case else None
    borrower = account.borrower if account else None
    return {
        "id": dispute.id,
        "case_id": dispute.case_id,
        "case_reference": f"CASE-{dispute.case_id:04d}",
        "masked_account": mask_account(account.account_number) if account else None,
        "reason_code": dispute.reason_code,
        "description": dispute.reason,
        "status": dispute.status,
        "owner_id": dispute.owner_id,
        "owner_username": dispute.owner.username if dispute.owner else None,
        "created_by": dispute.created_by,
        "created_by_username": dispute.creator.username if dispute.creator else None,
        "resolution_outcome": dispute.resolution_outcome,
        "resolution_note": dispute.resolution_note,
        "resolved_by": dispute.resolved_by,
        "resolved_by_username": dispute.resolver.username if dispute.resolver else None,
        "created_at": dispute.created_at,
        "resolved_at": dispute.resolved_at,
        "case_status": target_case.status if target_case else None,
        "borrower_name": borrower.full_name if borrower else None,
        "account_number": account.account_number if account else None,
        "phone": mask_phone(borrower.phone) if borrower else None,
    }


def _can_resolve_dispute(session: Session, caller: User, dispute: Dispute) -> bool:
    if caller.role == UserRole.AGENT:
        return False
    if caller.role == UserRole.EXECUTIVE:
        return True
    if dispute.owner_id is None:
        return True
    if caller.id == dispute.owner_id:
        return True

    owner = session.get(User, dispute.owner_id)
    if owner is None:
        return False
    # Higher manager in the owner's hierarchy tree may also resolve.
    if ROLE_HIERARCHY[caller.role] > ROLE_HIERARCHY[owner.role]:
        return owner.id in get_visible_user_ids(session, caller)
    return False


def raise_dispute(
    session: Session,
    *,
    case_id: int,
    agent: User,
    reason_code: DisputeReasonCode,
    description: str,
) -> dict[str, Any]:
    """Create an OPEN dispute on the agent's own case, assign to L2 manager, and set DISPUTED."""
    clean_desc = description.strip()
    if not clean_desc:
        raise DisputeError(400, "Dispute description is required.")

    case = (
        session.query(Case)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(Case.id == case_id)
        .first()
    )
    if case is None:
        raise DisputeError(404, "Case not found.")
    if case.assigned_agent_id != agent.id:
        raise DisputeError(403, "You can only raise disputes on cases assigned to you.")
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise DisputeError(409, f"Cannot raise a dispute on a {case.status.value} case.")

    existing_open = (
        session.query(Dispute)
        .filter(
            Dispute.case_id == case.id,
            Dispute.status.in_((DisputeStatus.OPEN, DisputeStatus.IN_REVIEW)),
        )
        .first()
    )
    if existing_open is not None:
        raise DisputeError(
            409,
            f"This case already has an open dispute (#{existing_open.id}). Wait for manager resolution.",
        )

    owner = resolve_escalation_manager(session, case)
    owner_id = owner.id if owner is not None else None
    now = utc_now()
    status_before = case.status

    dispute = Dispute(
        case_id=case.id,
        reason_code=reason_code.value,
        reason=clean_desc,
        status=DisputeStatus.OPEN,
        owner_id=owner_id,
        created_by=agent.id,
        created_at=now,
    )
    session.add(dispute)

    case.status = CaseStatus.DISPUTED
    case.updated_at = now
    session.flush()

    # Audit carries codes and IDs only; no borrower PII or freeform description text.
    log_action(
        session,
        action="DISPUTE_RAISED",
        entity_type="dispute",
        entity_id=str(dispute.id),
        actor_id=agent.id,
        actor_role=agent.role.value,
        details={
            "case_id": case.id,
            "dispute_id": dispute.id,
            "reason_code": reason_code.value,
            "owner_id": owner_id,
            "status_before": status_before.value,
            "status_after": case.status.value,
        },
    )
    session.commit()

    loaded = (
        session.query(Dispute)
        .options(
            joinedload(Dispute.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Dispute.owner),
            joinedload(Dispute.creator),
            joinedload(Dispute.resolver),
        )
        .filter(Dispute.id == dispute.id)
        .one()
    )
    return _serialize_dispute(loaded)


def list_disputes(
    session: Session,
    *,
    current_user: User,
    status_filter: DisputeStatus | None = None,
    case_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """Return paginated, role-scoped disputes with optional status and case_id filters."""
    query = (
        session.query(Dispute)
        .join(Case, Dispute.case_id == Case.id)
        .options(
            joinedload(Dispute.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Dispute.owner),
            joinedload(Dispute.creator),
            joinedload(Dispute.resolver),
        )
    )
    if current_user.role == UserRole.AGENT:
        query = query.filter(Case.assigned_agent_id == current_user.id)
    elif current_user.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, current_user)
        query = query.filter(
            or_(
                Dispute.owner_id.in_(visible_ids),
                Case.assigned_agent_id.in_(visible_ids),
                Case.assigned_agent_id.is_(None),
            )
        )

    if status_filter is not None:
        query = query.filter(Dispute.status == status_filter)
    if case_id is not None:
        query = query.filter(Dispute.case_id == case_id)

    total = query.count()
    rows = (
        query.order_by(Dispute.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [_serialize_dispute(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def list_case_disputes(session: Session, *, case_id: int) -> list[dict[str, Any]]:
    """Return all disputes for one visible case, newest first."""
    rows = (
        session.query(Dispute)
        .options(
            joinedload(Dispute.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Dispute.owner),
            joinedload(Dispute.creator),
            joinedload(Dispute.resolver),
        )
        .filter(Dispute.case_id == case_id)
        .order_by(Dispute.id.desc())
        .all()
    )
    return [_serialize_dispute(row) for row in rows]


def resolve_dispute(
    session: Session,
    *,
    dispute_id: int,
    manager: User,
    outcome: DisputeOutcome,
    note: str | None,
) -> dict[str, Any]:
    """Resolve a dispute as owner or higher manager (never marks a case PAID or CLOSED)."""
    dispute = (
        session.query(Dispute)
        .options(
            joinedload(Dispute.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Dispute.owner),
            joinedload(Dispute.creator),
            joinedload(Dispute.resolver),
        )
        .filter(Dispute.id == dispute_id)
        .first()
    )
    if dispute is None:
        raise DisputeError(404, "Dispute not found.")
    if not _can_resolve_dispute(session, manager, dispute):
        raise DisputeError(
            403,
            "Only the dispute owner or a higher manager in their tree can resolve this dispute.",
        )
    if dispute.status in (DisputeStatus.RESOLVED, DisputeStatus.REJECTED):
        raise DisputeError(409, f"Dispute is already {dispute.status.value}.")

    clean_note = note.strip() if note and note.strip() else None
    if outcome == DisputeOutcome.ADJUSTMENT_REQUIRED and not clean_note:
        raise DisputeError(400, "A note for the bank is required when outcome is ADJUSTMENT_REQUIRED.")

    case = dispute.case
    now = utc_now()
    status_before = case.status

    dispute.status = DisputeStatus.RESOLVED
    dispute.resolution_outcome = outcome.value
    dispute.resolution_note = clean_note
    dispute.resolved_by = manager.id
    dispute.resolved_at = now

    # NEVER set PAID or CLOSED here — only a CONFIRMED payment does that.
    if case.status not in (CaseStatus.PAID, CaseStatus.CLOSED):
        if outcome == DisputeOutcome.CONTINUE_COLLECTION:
            case.status = CaseStatus.IN_PROGRESS
        elif outcome == DisputeOutcome.ADJUSTMENT_REQUIRED:
            case.status = CaseStatus.DISPUTED
        elif outcome == DisputeOutcome.WITHDRAWN:
            case.status = _restore_active_status(session, case)
        case.updated_at = now

    session.flush()
    log_action(
        session,
        action="DISPUTE_RESOLVED",
        entity_type="dispute",
        entity_id=str(dispute.id),
        actor_id=manager.id,
        actor_role=manager.role.value,
        details={
            "case_id": case.id,
            "dispute_id": dispute.id,
            "outcome": outcome.value,
            "status_before": status_before.value,
            "status_after": case.status.value,
        },
    )
    session.commit()
    session.refresh(dispute)
    loaded = (
        session.query(Dispute)
        .options(
            joinedload(Dispute.case).joinedload(Case.account).joinedload(LoanAccount.borrower),
            joinedload(Dispute.owner),
            joinedload(Dispute.creator),
            joinedload(Dispute.resolver),
        )
        .filter(Dispute.id == dispute.id)
        .one()
    )
    return _serialize_dispute(loaded)
