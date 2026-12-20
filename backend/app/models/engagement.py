"""ORM models for visits, contacts, payments, links, promises, disputes, and notes."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, UTCDateTime, utc_now
from app.core.encryption import EncryptedString
from app.models.enums import (
    ContactChannel,
    ContactStatus,
    DisputeStatus,
    NoteSentiment,
    NoteSource,
    PaymentMode,
    PaymentStatus,
    PromiseStatus,
)

if TYPE_CHECKING:
    from app.models.cases import Case
    from app.models.users import User


class Visit(Base):
    """Field agent visit with GPS coordinates and timestamped outcome."""

    __tablename__ = "visits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    checkin_time: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome: Mapped[str] = mapped_column(String(120), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_action_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    captured_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="visits")
    agent: Mapped[User] = relationship(foreign_keys=[agent_id])


class ContactAttempt(Base):
    """Logged outbound contact attempt, including quiet-hours and frequency-cap blocks."""

    __tablename__ = "contact_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    channel: Mapped[ContactChannel] = mapped_column(
        Enum(ContactChannel, name="contact_channel", native_enum=False, validate_strings=True),
        nullable=False,
    )
    status: Mapped[ContactStatus] = mapped_column(
        Enum(ContactStatus, name="contact_status", native_enum=False, validate_strings=True),
        nullable=False,
    )
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sent_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    client_action_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    captured_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="contact_attempts")


class Payment(Base):
    """Idempotent payment record; only CONFIRMED payments may close or settle a case."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    payment_link_id: Mapped[int | None] = mapped_column(
        ForeignKey("payment_links.id"),
        nullable=True,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    mode: Mapped[PaymentMode] = mapped_column(
        Enum(PaymentMode, name="payment_mode", native_enum=False, validate_strings=True),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    gateway_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status", native_enum=False, validate_strings=True),
        nullable=False,
        default=PaymentStatus.INITIATED,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="payments")
    payment_link: Mapped[PaymentLink | None] = relationship(back_populates="payments")


class PaymentLink(Base):
    """One-time, expiring borrower payment link (no borrower login required)."""

    __tablename__ = "payment_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    token: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="payment_links")
    payments: Mapped[list[Payment]] = relationship(back_populates="payment_link")


class Promise(Base):
    """Borrower promise-to-pay with cancellation and escalation tracking."""

    __tablename__ = "promises"
    __table_args__ = (
        CheckConstraint("promised_amount > 0", name="ck_promises_amount_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    promised_date: Mapped[date] = mapped_column(Date, nullable=False)
    promised_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[PromiseStatus] = mapped_column(
        Enum(PromiseStatus, name="promise_status", native_enum=False, validate_strings=True, length=16),
        nullable=False,
        default=PromiseStatus.OPEN,
    )
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    escalated_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    client_action_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    captured_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="promises")
    escalation_owner: Mapped[User | None] = relationship(foreign_keys=[escalated_to])
    creator: Mapped[User] = relationship(foreign_keys=[created_by])


class Dispute(Base):
    """Borrower dispute routed to an owner manager for resolution."""

    __tablename__ = "disputes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    reason_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[DisputeStatus] = mapped_column(
        Enum(DisputeStatus, name="dispute_status", native_enum=False, validate_strings=True, length=16),
        nullable=False,
        default=DisputeStatus.OPEN,
    )
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolution_outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="disputes")
    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])
    creator: Mapped[User | None] = relationship(foreign_keys=[created_by])
    resolver: Mapped[User | None] = relationship(foreign_keys=[resolved_by])


class BorrowerNote(Base):
    """Typed or voice-transcribed borrower note with encrypted text and rule-based sentiment."""

    __tablename__ = "borrower_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    text: Mapped[str] = mapped_column(EncryptedString(), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    source: Mapped[NoteSource] = mapped_column(
        Enum(NoteSource, name="note_source", native_enum=False, validate_strings=True),
        nullable=False,
        default=NoteSource.TYPED,
    )
    reason_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    stated_promise_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    sentiment: Mapped[NoteSentiment | None] = mapped_column(
        Enum(NoteSentiment, name="note_sentiment", native_enum=False, validate_strings=True),
        nullable=True,
    )
    sentiment_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    sentiment_matches: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    sentiment_original: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sentiment_original_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    sentiment_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    sentiment_overridden_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    sentiment_overridden_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    client_action_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    captured_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    case: Mapped[Case] = relationship(back_populates="borrower_notes")
    agent: Mapped[User] = relationship(foreign_keys=[agent_id])
    overridden_by_user: Mapped[User | None] = relationship(foreign_keys=[sentiment_overridden_by])
