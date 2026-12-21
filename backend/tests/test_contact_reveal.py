"""Tests for Module 9A audited phone reveal endpoint."""

from __future__ import annotations

import json
import logging
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine  # noqa: E402
from app.core.database import get_db, init_db  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.enums import CaseChannel, CaseStatus, UserRole  # noqa: E402
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402

TEST_SECRET = "test-secret-key-for-recoveriq-contact-reveal"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
        max_failed_logins=5,
        lockout_minutes=15,
        environment="test",
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_contact_reveal.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as session:
        l2 = User(
            username="l2manager",
            password_hash=hash_password("Pass123!"),
            full_name="L2 Manager",
            role=UserRole.L2_MANAGER,
        )
        session.add(l2)
        session.flush()
        a1 = User(
            username="agent1",
            password_hash=hash_password("Pass123!"),
            full_name="Agent One",
            role=UserRole.AGENT,
            manager_id=l2.id,
            pin_codes=["411030"],
        )
        a2 = User(
            username="agent2",
            password_hash=hash_password("Pass123!"),
            full_name="Agent Two",
            role=UserRole.AGENT,
            manager_id=l2.id,
            pin_codes=["422001"],
        )
        session.add_all([a1, a2])
        session.flush()

        b1 = Borrower(
            full_name="Ramesh Patil",
            phone="9876543210",
            email="ramesh@demo.invalid",
            address="12 Sadashiv Peth",
            city="Pune",
            state="Maharashtra",
            pin_code="411030",
        )
        b2 = Borrower(
            full_name="Sneha Kulkarni",
            phone="9811122233",
            email="sneha@demo.invalid",
            address="9 College Road",
            city="Nashik",
            state="Maharashtra",
            pin_code="422001",
        )
        session.add_all([b1, b2])
        session.flush()

        acc1 = LoanAccount(
            account_number="REV-ACC-0001",
            borrower_id=b1.id,
            loan_amount=Decimal("100000.00"),
            emi_amount=Decimal("5000.00"),
            overdue_amount=Decimal("48000.00"),
            missed_emis=3,
            dpd=92,
        )
        acc2 = LoanAccount(
            account_number="REV-ACC-0002",
            borrower_id=b2.id,
            loan_amount=Decimal("50000.00"),
            emi_amount=Decimal("3000.00"),
            overdue_amount=Decimal("6500.00"),
            missed_emis=1,
            dpd=12,
        )
        session.add_all([acc1, acc2])
        session.flush()

        c1 = Case(
            account_id=acc1.id,
            status=CaseStatus.ASSIGNED,
            channel=CaseChannel.FIELD,
            risk_score=87,
            assigned_agent_id=a1.id,
        )
        c2 = Case(
            account_id=acc2.id,
            status=CaseStatus.PAID,
            channel=CaseChannel.FIELD,
            risk_score=30,
            assigned_agent_id=a1.id,
        )
        session.add_all([c1, c2])
        session.commit()
    try:
        yield SessionLocal
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_session_factory, test_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    def _override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(app_main, "init_db", lambda: None)
    app_main.app.dependency_overrides[get_db] = _override_get_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        with TestClient(app_main.app) as test_client:
            yield test_client
    finally:
        app_main.app.dependency_overrides.clear()


def _headers(db_session_factory, settings: Settings, username: str) -> dict[str, str]:
    with db_session_factory() as session:
        user = session.query(User).filter_by(username=username).one()
        token = create_access_token(user_id=user.id, role=user.role, settings=settings)
    return {"Authorization": f"Bearer {token}"}


def test_reveal_contact_audited_no_store_and_no_pii_in_logs(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    a1_headers = _headers(db_session_factory, test_settings, "agent1")
    a2_headers = _headers(db_session_factory, test_settings, "agent2")
    l2_headers = _headers(db_session_factory, test_settings, "l2manager")

    with db_session_factory() as session:
        open_case_id = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "REV-ACC-0001")
            .one()
            .id
        )
        paid_case_id = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "REV-ACC-0002")
            .one()
            .id
        )

    # Another agent's case -> 403.
    other_resp = client.post(
        f"/cases/{open_case_id}/reveal-contact",
        headers=a2_headers,
        json={"reason": "CALL_BORROWER"},
    )
    assert other_resp.status_code == 403

    # Managers cannot reveal full phone -> 403.
    mgr_resp = client.post(
        f"/cases/{open_case_id}/reveal-contact",
        headers=l2_headers,
        json={"reason": "CALL_BORROWER"},
    )
    assert mgr_resp.status_code == 403

    # Closed/PAID case -> 409.
    closed_resp = client.post(
        f"/cases/{paid_case_id}/reveal-contact",
        headers=a1_headers,
        json={"reason": "VERIFY_IDENTITY"},
    )
    assert closed_resp.status_code == 409

    # Valid reveal returns full phone once, Cache-Control: no-store, no email/address, and audits safely.
    with caplog.at_level(logging.DEBUG):
        resp = client.post(
            f"/cases/{open_case_id}/reveal-contact",
            headers=a1_headers,
            json={"reason": "CALL_BORROWER"},
        )
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "no-store"
    body = resp.json()
    assert body == {
        "case_id": open_case_id,
        "phone": "9876543210",
        "reason": "CALL_BORROWER",
        "expires_in_seconds": 30,
    }
    assert "9876543210" not in caplog.text

    with db_session_factory() as session:
        audit = (
            session.query(AuditLog)
            .filter(AuditLog.action == "CONTACT_REVEALED")
            .one()
        )
        assert audit.entity_type == "CASE"
        assert audit.entity_id == str(open_case_id)
        assert audit.details["reason"] == "CALL_BORROWER"
        assert "9876543210" not in json.dumps(audit.details)

    # Manager case detail reports contact_reveal_count == 1.
    mgr_detail = client.get(f"/cases/{open_case_id}", headers=l2_headers)
    assert mgr_detail.status_code == 200
    assert mgr_detail.json()["contact_reveal_count"] == 1


def test_reveal_contact_rate_limit_20_per_hour(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    a1_headers = _headers(db_session_factory, test_settings, "agent1")
    with db_session_factory() as session:
        open_case_id = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "REV-ACC-0001")
            .one()
            .id
        )

    for _ in range(20):
        ok = client.post(
            f"/cases/{open_case_id}/reveal-contact",
            headers=a1_headers,
            json={"reason": "VERIFY_IDENTITY"},
        )
        assert ok.status_code == 200

    blocked = client.post(
        f"/cases/{open_case_id}/reveal-contact",
        headers=a1_headers,
        json={"reason": "VERIFY_IDENTITY"},
    )
    assert blocked.status_code == 429
