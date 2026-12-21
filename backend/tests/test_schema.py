"""Schema, constraint, index, UTC timestamp, and settlement-guard tests."""

from __future__ import annotations

import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session, configure_mappers

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings  # noqa: E402
from tests.db_helper import create_test_engine  # noqa: E402
from app.core.database import get_database_url, init_db  # noqa: E402
from app.models import (  # noqa: E402
    DEFAULT_CONFIG_SETTINGS,
    Allocation,
    AuditLog,
    Borrower,
    BorrowerNote,
    Case,
    CaseChannel,
    CaseStatus,
    ConfigSetting,
    ContactAttempt,
    ContactChannel,
    ContactStatus,
    Dispute,
    DisputeStatus,
    LoanAccount,
    NoteSentiment,
    NoteSource,
    Payment,
    PaymentLink,
    PaymentMode,
    PaymentStatus,
    Promise,
    PromiseStatus,
    RiskScore,
    User,
    UserRole,
    Visit,
    mark_case_paid_or_closed,
)

EXPECTED_TABLES = {
    "users",
    "borrowers",
    "loan_accounts",
    "cases",
    "risk_scores",
    "case_score_overrides",
    "allocations",
    "visits",
    "contact_attempts",
    "payments",
    "payment_links",
    "promises",
    "disputes",
    "borrower_notes",
    "audit_logs",
    "config_settings",
    "scoring_suggestions",
    "agent_shifts",
    "agent_locations",
}


@pytest.fixture()
def db_engine(tmp_path: Path):
    """Create an isolated SQLite database engine with all schema tables initialized."""
    db_path = tmp_path / "test_recoveriq.db"
    test_engine = create_test_engine(db_path)
    init_db(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture()
def session(db_engine):
    """Yield a fresh SQLAlchemy session bound to the isolated test engine."""
    with Session(bind=db_engine) as db:
        yield db


def _seed_minimal_case(session: Session, account_number: str = "ACC-0001") -> tuple[User, LoanAccount, Case]:
    """Create a minimal agent, borrower, loan account, and case for constraint tests."""
    agent = session.query(User).filter_by(username="test_agent").first()
    if agent is None:
        agent = User(
            username="test_agent",
            password_hash="hashed-placeholder",
            full_name="Test Agent",
            role=UserRole.AGENT,
            pin_codes=["411030"],
        )
        session.add(agent)
        session.flush()

    borrower = Borrower(
        full_name="Test Borrower",
        phone="9800000210",
        city="Pune",
        state="Maharashtra",
        pin_code="411030",
        preferred_language="mr",
    )
    session.add(borrower)
    session.flush()

    account = LoanAccount(
        account_number=account_number,
        borrower_id=borrower.id,
        loan_amount=Decimal("100000.00"),
        emi_amount=Decimal("16000.00"),
        overdue_amount=Decimal("48000.00"),
        missed_emis=3,
        dpd=92,
        last_payment_date=date(2026, 9, 1),
    )
    session.add(account)
    session.flush()

    case = Case(
        account_id=account.id,
        status=CaseStatus.NEW,
        channel=CaseChannel.FIELD,
        risk_score=87,
        is_default=True,
        assigned_agent_id=agent.id,
    )
    session.add(case)
    session.commit()
    return agent, account, case


def test_tables_and_default_config_created(db_engine, session: Session) -> None:
    """All 15 tables, ORM mappers, and idempotent config_settings defaults are created."""
    configure_mappers()
    table_names = set(inspect(db_engine).get_table_names())
    assert EXPECTED_TABLES.issubset(table_names)
    assert len(EXPECTED_TABLES & table_names) == 19

    # Re-running init_db must be idempotent and not duplicate config rows.
    init_db(db_engine)
    rows = session.query(ConfigSetting).all()
    assert {r.key: r.value for r in rows} == DEFAULT_CONFIG_SETTINGS
    assert len(rows) == len(DEFAULT_CONFIG_SETTINGS)


def test_required_indexes_exist(db_engine) -> None:
    """Required lookup indexes exist on status, assigned_agent_id, pin_code, and dpd."""
    inspector = inspect(db_engine)

    def indexed_columns(table: str) -> set[str]:
        cols: set[str] = set()
        for idx in inspector.get_indexes(table):
            cols.update(idx["column_names"])
        return cols

    assert "status" in indexed_columns("cases")
    assert "assigned_agent_id" in indexed_columns("cases")
    assert "pin_code" in indexed_columns("borrowers")
    assert "dpd" in indexed_columns("loan_accounts")


def test_duplicate_case_for_same_account_fails(session: Session) -> None:
    """Enforce strictly one case per loan account via UNIQUE(cases.account_id)."""
    _, account, _ = _seed_minimal_case(session, account_number="ACC-UNIQ-1")
    duplicate_case = Case(account_id=account.id, status=CaseStatus.NEW, channel=CaseChannel.DIGITAL)
    session.add(duplicate_case)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_duplicate_payment_idempotency_key_fails(session: Session) -> None:
    """Enforce payment idempotency via UNIQUE(payments.idempotency_key)."""
    _, _, case = _seed_minimal_case(session, account_number="ACC-PAY-1")
    p1 = Payment(
        case_id=case.id,
        amount=Decimal("6500.00"),
        mode=PaymentMode.LINK,
        idempotency_key="idem-abc-123",
        status=PaymentStatus.INITIATED,
    )
    p2 = Payment(
        case_id=case.id,
        amount=Decimal("6500.00"),
        mode=PaymentMode.LINK,
        idempotency_key="idem-abc-123",
        status=PaymentStatus.CONFIRMED,
    )
    session.add(p1)
    session.commit()

    session.add(p2)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_other_unique_constraints_and_foreign_keys(session: Session) -> None:
    """UNIQUE constraints on tokens/accounts/usernames/config/audit and FKs are enforced."""
    agent, account, case = _seed_minimal_case(session, account_number="ACC-OTHER-1")

    # Duplicate payment link token
    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    session.add(PaymentLink(case_id=case.id, token="tok-once-1", expires_at=expires))
    session.commit()
    session.add(PaymentLink(case_id=case.id, token="tok-once-1", expires_at=expires))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Duplicate loan account number
    session.add(
        LoanAccount(
            account_number="ACC-OTHER-1",
            borrower_id=account.borrower_id,
            loan_amount=Decimal("1000.00"),
            emi_amount=Decimal("500.00"),
            overdue_amount=Decimal("500.00"),
            missed_emis=1,
            dpd=5,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Duplicate username
    session.add(
        User(
            username=agent.username,
            password_hash="other",
            full_name="Duplicate User",
            role=UserRole.AGENT,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Duplicate config key
    session.add(ConfigSetting(key="default_missed_emis", value="4"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Duplicate audit hash
    session.add(AuditLog(action="TEST", entity_type="case", entity_id="1", hash="a" * 64))
    session.commit()
    session.add(AuditLog(action="TEST2", entity_type="case", entity_id="1", hash="a" * 64))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Foreign key enforcement on SQLite
    session.add(Case(account_id=999999, status=CaseStatus.NEW, channel=CaseChannel.DIGITAL))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_enum_and_check_constraints(session: Session) -> None:
    """Invalid enums, out-of-range risk scores, and non-positive amounts are rejected."""
    _, _, case = _seed_minimal_case(session, account_number="ACC-CHK-1")

    session.add(RiskScore(case_id=case.id, score=105, reasons=["bad"], model_version="v1"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    session.add(
        Payment(
            case_id=case.id,
            amount=Decimal("0.00"),
            mode=PaymentMode.ON_SPOT,
            idempotency_key="idem-zero",
            status=PaymentStatus.INITIATED,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    session.add(Case(account_id=999, status="INVALID_STATUS", channel=CaseChannel.DIGITAL))  # type: ignore[arg-type]
    with pytest.raises((IntegrityError, StatementError, LookupError)):
        session.flush()
    session.rollback()


def test_utc_timestamps_and_full_model_roundtrip(session: Session) -> None:
    """Timestamps return timezone-aware UTC and all remaining tables persist cleanly."""
    agent, _, case = _seed_minimal_case(session, account_number="ACC-RT-1")
    session.add_all(
        [
            RiskScore(case_id=case.id, score=80, reasons=["dpd>60"], model_version="v1"),
            RiskScore(case_id=case.id, score=87, reasons=["broken_promise"], model_version="v2"),
            Allocation(case_id=case.id, agent_id=agent.id, allocated_by=agent.id, reason="pin match"),
            Visit(case_id=case.id, agent_id=agent.id, latitude=18.52, longitude=73.85, outcome="met"),
            ContactAttempt(
                case_id=case.id,
                channel=ContactChannel.WHATSAPP,
                status=ContactStatus.BLOCKED_QUIET_HOURS,
                message="Reminder",
            ),
            Promise(
                case_id=case.id,
                promised_date=date(2026, 12, 25),
                promised_amount=Decimal("10000.00"),
                status=PromiseStatus.OPEN,
                created_by=agent.id,
            ),
            Dispute(case_id=case.id, reason="Fee mismatch", status=DisputeStatus.OPEN, owner_id=agent.id),
            BorrowerNote(
                case_id=case.id,
                agent_id=agent.id,
                text="Will pay next Friday",
                language="mr",
                source=NoteSource.VOICE,
                sentiment=NoteSentiment.NEUTRAL,
            ),
            AuditLog(
                actor_id=agent.id,
                actor_role=UserRole.AGENT.value,
                action="NOTE_ADDED",
                entity_type="case",
                entity_id=str(case.id),
                details={"source": "VOICE"},
                prev_hash=None,
                hash="b" * 64,
            ),
        ]
    )
    session.commit()

    refreshed = session.get(Case, case.id)
    assert refreshed is not None
    assert refreshed.created_at.tzinfo == timezone.utc
    assert refreshed.updated_at.tzinfo == timezone.utc
    assert len(refreshed.risk_scores) == 2
    assert len(refreshed.borrower_notes) == 1
    assert refreshed.borrower_notes[0].created_at.tzinfo == timezone.utc


def test_case_paid_or_closed_requires_confirmed_payment(session: Session) -> None:
    """Settlement helper rejects PAID/CLOSED unless a CONFIRMED payment exists for the case."""
    _, _, case_a = _seed_minimal_case(session, account_number="ACC-GUARD-A")
    _, _, case_b = _seed_minimal_case(session, account_number="ACC-GUARD-B")

    unsaved_case = Case(account_id=999, status=CaseStatus.NEW, channel=CaseChannel.DIGITAL)
    with pytest.raises(ValueError, match="persisted"):
        mark_case_paid_or_closed(session, unsaved_case, CaseStatus.PAID)

    with pytest.raises(ValueError, match="PAID or CLOSED"):
        mark_case_paid_or_closed(session, case_a, CaseStatus.IN_PROGRESS)

    # No payments yet
    with pytest.raises(ValueError, match="CONFIRMED payment"):
        mark_case_paid_or_closed(session, case_a, CaseStatus.PAID)

    # Only INITIATED and FAILED payments on case_a
    p_init = Payment(
        case_id=case_a.id,
        amount=Decimal("1000.00"),
        mode=PaymentMode.LINK,
        idempotency_key="idem-init",
        status=PaymentStatus.INITIATED,
    )
    p_fail = Payment(
        case_id=case_a.id,
        amount=Decimal("1000.00"),
        mode=PaymentMode.LINK,
        idempotency_key="idem-fail",
        status=PaymentStatus.FAILED,
    )
    # CONFIRMED payment belonging to a DIFFERENT case (case_b)
    p_other_confirmed = Payment(
        case_id=case_b.id,
        amount=Decimal("6500.00"),
        mode=PaymentMode.LINK,
        idempotency_key="idem-other-ok",
        gateway_reference="GW-B",
        status=PaymentStatus.CONFIRMED,
        confirmed_at=datetime.now(timezone.utc),
    )
    session.add_all([p_init, p_fail, p_other_confirmed])
    session.commit()

    with pytest.raises(ValueError, match="CONFIRMED payment"):
        mark_case_paid_or_closed(session, case_a, CaseStatus.CLOSED)
    with pytest.raises(ValueError, match="CONFIRMED payment"):
        mark_case_paid_or_closed(session, case_a, CaseStatus.PAID, payment_id=p_other_confirmed.id)

    # Confirm a payment on case_a -> PAID and CLOSED are now allowed.
    p_ok = Payment(
        case_id=case_a.id,
        amount=Decimal("48000.00"),
        mode=PaymentMode.LINK,
        idempotency_key="idem-ok-a",
        gateway_reference="GW-A",
        status=PaymentStatus.CONFIRMED,
        confirmed_at=datetime.now(timezone.utc),
    )
    session.add(p_ok)
    session.commit()

    mark_case_paid_or_closed(session, case_a, CaseStatus.PAID, payment_id=p_ok.id)
    session.commit()
    assert case_a.status == CaseStatus.PAID

    mark_case_paid_or_closed(session, case_a, CaseStatus.CLOSED)
    session.commit()
    assert case_a.status == CaseStatus.CLOSED


def test_app_startup_initializes_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FastAPI lifespan calls init_db on startup and exposes only Module 2 auth routes."""
    db_path = tmp_path / "startup.db"
    startup_engine = create_test_engine(db_path)
    monkeypatch.setattr(app_main, "init_db", lambda: init_db(startup_engine))

    async def _run_lifespan() -> None:
        async with app_main.app.router.lifespan_context(app_main.app):
            pass

    asyncio.run(_run_lifespan())
    assert EXPECTED_TABLES.issubset(set(inspect(startup_engine).get_table_names()))
    startup_engine.dispose()

    custom_routes = list(app_main.app.openapi()["paths"].keys())
    assert custom_routes
    assert all(
        path.startswith(
            (
                "/health",
                "/ready",
                "/auth",
                "/cases",
                "/allocation",
                "/config",
                "/agent",
                "/nudges",
                "/pay",
                "/payments",
                "/mock-gateway",
                "/webhooks",
                "/promises",
                "/escalations",
                "/disputes",
                "/dashboard",
                "/manager",
                "/audit",
                "/notes",
                "/sync",
                "/learning",
            )
        )
        for path in custom_routes
    )


def test_default_database_url_is_absolute_and_cwd_independent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default SQLite DATABASE_URL resolves to backend/recoveriq.db from any working directory."""
    expected_db = (BACKEND_DIR / "recoveriq.db").resolve()
    monkeypatch.delenv("DATABASE_URL", raising=False)

    urls: list[str] = []
    settings_urls: list[str] = []
    for folder in (tmp_path, BACKEND_DIR, BACKEND_DIR.parent):
        monkeypatch.chdir(folder)
        urls.append(get_database_url())
        settings_urls.append(Settings(_env_file=None, secret_key="x" * 24).database_url)

    assert len(set(urls)) == 1
    assert set(settings_urls) == set(urls)
    db_file = Path(make_url(urls[0]).database or "")
    assert db_file.is_absolute()
    assert db_file.resolve() == expected_db
