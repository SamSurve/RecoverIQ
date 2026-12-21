"""ORM models for cases, risk score history, allocations, and settlement guard."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.core.database import Base, UTCDateTime, utc_now
from app.models.enums import CaseChannel, CaseStatus, PaymentStatus

if TYPE_CHECKING:
    from app.models.engagement import (
        BorrowerNote,
        ContactAttempt,
        Dispute,
        Payment,
        PaymentLink,
        Promise,
        Visit,
    )
    from app.models.users import LoanAccount, User


class Case(Base):
    """Single collection case per loan account.

    IMPORTANT: A case may transition to PAID or CLOSED ONLY when at least one
    CONFIRMED payment exists for that case. Always call mark_case_paid_or_closed()
    rather than setting status directly.
    """

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint(
            "risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 100)",
            name="ck_cases_risk_score_range",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("loan_accounts.id"), unique=True, nullable=False)
    status: Mapped[CaseStatus] = mapped_column(
        Enum(CaseStatus, name="case_status", native_enum=False, validate_strings=True),
        nullable=False,
        default=CaseStatus.NEW,
        index=True,
    )
    channel: Mapped[CaseChannel | None] = mapped_column(
        Enum(CaseChannel, name="case_channel", native_enum=False, validate_strings=True),
        nullable=True,
        default=None,
    )
    risk_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    assigned_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    branch: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    region: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    portfolio_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    next_action: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    next_action_note: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    account: Mapped[LoanAccount] = relationship(back_populates="case")
    assigned_agent: Mapped[User | None] = relationship(foreign_keys=[assigned_agent_id])
    risk_scores: Mapped[list[RiskScore]] = relationship(back_populates="case")
    score_overrides: Mapped[list[CaseScoreOverride]] = relationship(back_populates="case")
    allocations: Mapped[list[Allocation]] = relationship(back_populates="case")
    visits: Mapped[list[Visit]] = relationship(back_populates="case")
    contact_attempts: Mapped[list[ContactAttempt]] = relationship(back_populates="case")
    payments: Mapped[list[Payment]] = relationship(back_populates="case")
    payment_links: Mapped[list[PaymentLink]] = relationship(back_populates="case")
    promises: Mapped[list[Promise]] = relationship(back_populates="case")
    disputes: Mapped[list[Dispute]] = relationship(back_populates="case")
    borrower_notes: Mapped[list[BorrowerNote]] = relationship(back_populates="case")


class RiskScore(Base):
    """Append-only history of computed risk scores and reasons for a case."""

    __tablename__ = "risk_scores"
    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 100", name="ck_risk_scores_score_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    case: Mapped[Case] = relationship(back_populates="risk_scores")


class CaseScoreOverride(Base):
    """Temporary manager score override stored separately from computed risk_scores."""

    __tablename__ = "case_score_overrides"
    __table_args__ = (
        CheckConstraint(
            "original_score >= 0 AND original_score <= 100",
            name="ck_score_overrides_original_range",
        ),
        CheckConstraint(
            "override_score >= 0 AND override_score <= 100",
            name="ck_score_overrides_override_range",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    original_score: Mapped[int] = mapped_column(Integer, nullable=False)
    override_score: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    expired_audited_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="score_overrides")
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
    revoker: Mapped[User | None] = relationship(foreign_keys=[revoked_by])


class Allocation(Base):
    """Immutable log of agent assignments and reassignments for a case."""

    __tablename__ = "allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    allocated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    case: Mapped[Case] = relationship(back_populates="allocations")
    agent: Mapped[User] = relationship(foreign_keys=[agent_id])
    allocator: Mapped[User | None] = relationship(foreign_keys=[allocated_by])


def mark_case_paid_or_closed(
    session: Session,
    case: Case,
    target_status: CaseStatus,
    payment_id: int | None = None,
) -> Case:
    """Enforce that a case becomes PAID or CLOSED only after a CONFIRMED payment."""
    from app.models.engagement import Payment

    if target_status not in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise ValueError(
            f"target_status must be PAID or CLOSED, got {target_status.value}."
        )
    if case.id is None:
        raise ValueError("Case must be persisted before marking it PAID or CLOSED.")

    query = session.query(Payment).filter(
        Payment.case_id == case.id,
        Payment.status == PaymentStatus.CONFIRMED,
    )
    if payment_id is not None:
        query = query.filter(Payment.id == payment_id)

    confirmed_payment = query.first()
    if confirmed_payment is None:
        raise ValueError(
            f"Case {case.id} cannot be marked {target_status.value} without a CONFIRMED payment."
        )

    case.status = target_status
    case.updated_at = utc_now()
    return case
