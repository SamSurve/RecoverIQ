"""ORM models for internal users, borrowers, and loan accounts."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, UTCDateTime
from app.core.encryption import EncryptedString, compute_phone_hash
from app.models.enums import UserRole


class User(Base):
    """Authenticated RecoverIQ staff member across the four RBAC roles."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False, validate_strings=True),
        nullable=False,
    )
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    pin_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    branch: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    region: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    manager: Mapped[User | None] = relationship(remote_side=[id], back_populates="subordinates")
    subordinates: Mapped[list[User]] = relationship(back_populates="manager")


class Borrower(Base):
    """Borrower profile (no login; borrower only uses one-time payment links)."""

    __tablename__ = "borrowers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str] = mapped_column(EncryptedString(), nullable=False)
    phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    address: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    pin_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    preferred_language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    do_not_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    do_not_contact_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    do_not_contact_source: Mapped[str | None] = mapped_column(String(32), nullable=True)

    loan_accounts: Mapped[list[LoanAccount]] = relationship(back_populates="borrower")


@event.listens_for(Borrower, "before_insert")
@event.listens_for(Borrower, "before_update")
def _sync_borrower_phone_hash(_mapper: object, _connection: object, target: Borrower) -> None:
    """Keep blind index phone_hash synchronized with normalized phone before persistence."""
    target.phone_hash = compute_phone_hash(target.phone)


class LoanAccount(Base):
    """Overdue loan account; maps 1-to-1 to at most one Case."""

    __tablename__ = "loan_accounts"
    __table_args__ = (
        CheckConstraint("loan_amount >= 0", name="ck_loan_accounts_loan_amount_nonneg"),
        CheckConstraint("emi_amount >= 0", name="ck_loan_accounts_emi_amount_nonneg"),
        CheckConstraint("overdue_amount >= 0", name="ck_loan_accounts_overdue_amount_nonneg"),
        CheckConstraint("missed_emis >= 0", name="ck_loan_accounts_missed_emis_nonneg"),
        CheckConstraint("dpd >= 0", name="ck_loan_accounts_dpd_nonneg"),
        CheckConstraint("broken_promises >= 0", name="ck_loan_accounts_broken_promises_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    borrower_id: Mapped[int] = mapped_column(ForeignKey("borrowers.id"), nullable=False, index=True)
    loan_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    emi_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    overdue_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    missed_emis: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dpd: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    broken_promises: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    borrower: Mapped[Borrower] = relationship(back_populates="loan_accounts")
    case: Mapped[Case | None] = relationship(back_populates="account", uselist=False)


from app.models.cases import Case  # noqa: E402, F401 - resolve forward reference
