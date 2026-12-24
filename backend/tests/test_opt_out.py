"""Tests for Module 9A borrower opt-out, nudge skipping, manager preference updates, and payment flow."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine, is_postgres_test_env  # noqa: E402
from app.core.database import create_engine_for_url, get_db, init_db  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.engagement import ContactAttempt  # noqa: E402
from app.models.enums import CaseChannel, CaseStatus, ContactStatus, UserRole  # noqa: E402
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402

TEST_SECRET = "test-secret-key-for-recoveriq-opt-out"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-opt-out"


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
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
        environment="test",
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_opt_out.db"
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
            pin_codes=["422001"],
        )
        session.add(a1)
        session.flush()

        b = Borrower(
            full_name="Sneha Kulkarni",
            phone="9822334455",
            email="sneha@demo.invalid",
            address="9 College Road",
            city="Nashik",
            state="Maharashtra",
            pin_code="422001",
            preferred_language="mr",
        )
        session.add(b)
        session.flush()

        acc = LoanAccount(
            account_number="OPT-ACC-0001",
            borrower_id=b.id,
            loan_amount=Decimal("50000.00"),
            emi_amount=Decimal("3250.00"),
            overdue_amount=Decimal("6500.00"),
            missed_emis=1,
            dpd=12,
        )
        session.add(acc)
        session.flush()

        c = Case(
            account_id=acc.id,
            status=CaseStatus.ASSIGNED,
            channel=CaseChannel.DIGITAL,
            risk_score=22,
            assigned_agent_id=a1.id,
        )
        session.add(c)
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


def test_opt_out_stops_nudges_allows_payment_and_audits_without_pii(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    l2_h = _headers(db_session_factory, test_settings, "l2manager")
    a1_h = _headers(db_session_factory, test_settings, "agent1")

    with db_session_factory() as session:
        case_id = session.query(Case).one().id
        borrower_id = session.query(Borrower).one().id

    # Invalid token returns generic response matching GET /pay/{token}.
    bad_get = client.get("/pay/not-a-real-token")
    bad_opt = client.post("/pay/not-a-real-token/opt-out")
    assert bad_opt.status_code == bad_get.status_code == 404
    assert bad_opt.json()["detail"] == bad_get.json()["detail"]

    day_10_ist = datetime.now(ZoneInfo("Asia/Kolkata")).replace(hour=10, minute=0, second=0, microsecond=0)
    day_11_ist = day_10_ist.replace(hour=11)

    # Send initial nudge at 10 AM IST to create a valid payment link.
    first_nudge = client.post(
        f"/cases/{case_id}/nudges",
        headers=l2_h,
        json={"channel": "WHATSAPP", "at": day_10_ist.isoformat()},
    )
    assert first_nudge.status_code == 200
    assert first_nudge.json()["status"] == "SENT"
    token = first_nudge.json()["payment_link"]["token"]

    # Borrower opts out via valid unused link.
    opt_res = client.post(f"/pay/{token}/opt-out")
    assert opt_res.status_code == 200
    assert opt_res.json()["opted_out"] is True
    assert "will not receive more reminder messages" in opt_res.json()["message"]
    assert "still pay with this link" in opt_res.json()["message"]

    # Repeat click is idempotent.
    opt_again = client.post(f"/pay/{token}/opt-out")
    assert opt_again.status_code == 200
    assert opt_again.json()["opted_out"] is True

    # Audit row records BORROWER_OPTED_OUT with ids only (zero PII).
    with db_session_factory() as session:
        b = session.get(Borrower, borrower_id)
        assert b.do_not_contact is True
        assert b.do_not_contact_source == "BORROWER_LINK"
        assert b.do_not_contact_at is not None

        audits = session.query(AuditLog).filter(AuditLog.action == "BORROWER_OPTED_OUT").all()
        assert len(audits) == 1
        blob = json.dumps(audits[0].details)
        assert "9822334455" not in blob
        assert "sneha@demo.invalid" not in blob
        assert "Sneha" not in blob

    # Subsequent nudge is skipped with DO_NOT_CONTACT and stored in contact history.
    skipped_nudge = client.post(
        f"/cases/{case_id}/nudges",
        headers=l2_h,
        json={"channel": "SMS", "at": day_11_ist.isoformat()},
    )
    assert skipped_nudge.status_code == 200
    assert skipped_nudge.json()["status"] == "SKIPPED"
    assert "DO_NOT_CONTACT" in skipped_nudge.json()["reason"]
    assert skipped_nudge.json()["payment_link"] is None

    history = client.get(f"/cases/{case_id}/contact-attempts", headers=l2_h)
    assert history.status_code == 200
    assert any(
        item["status"] == ContactStatus.SKIPPED.value and "DO_NOT_CONTACT" in item["reason"]
        for item in history.json()["items"]
    )

    with db_session_factory() as session:
        skipped_row = (
            session.query(ContactAttempt)
            .filter(ContactAttempt.status == ContactStatus.SKIPPED)
            .one()
        )
        assert "DO_NOT_CONTACT" in skipped_row.message

    # Field visits remain allowed even after opt-out.
    visit_res = client.post(
        f"/cases/{case_id}/visits",
        headers=a1_h,
        json={"latitude": 20.0, "longitude": 73.78, "outcome": "MET_BORROWER", "notes": "Discussed plan"},
    )
    assert visit_res.status_code == 200

    # Payment link STILL works after opt-out and confirms settlement cleanly.
    link_preview = client.get(f"/pay/{token}")
    assert link_preview.status_code == 200
    assert link_preview.json()["do_not_contact"] is True

    init_pay = client.post(
        f"/pay/{token}/initiate",
        headers={"Idempotency-Key": "opt-out-pay-key-1"},
        json={"amount": "6500.00"},
    )
    assert init_pay.status_code == 200
    gw = client.post(
        "/mock-gateway/pay",
        json={"gateway_reference": init_pay.json()["gateway_reference"], "outcome": "SUCCESS"},
    )
    assert gw.status_code == 200
    assert gw.json()["webhook_response"]["case_status"] == CaseStatus.PAID.value

    # Once link is used/paid, opt-out returns generic 404.
    used_opt = client.post(f"/pay/{token}/opt-out")
    assert used_opt.status_code == 404


def test_manager_can_set_and_clear_opt_out_while_agent_cannot(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    l2_h = _headers(db_session_factory, test_settings, "l2manager")
    a1_h = _headers(db_session_factory, test_settings, "agent1")

    with db_session_factory() as session:
        case_id = session.query(Case).one().id

    # Agent cannot set or clear opt-out -> 403.
    agent_try = client.post(
        f"/cases/{case_id}/contact-preference",
        headers=a1_h,
        json={"do_not_contact": True, "reason": "Requested on visit"},
    )
    assert agent_try.status_code == 403

    # Manager sets opt-out with reason (also verifies accidental phone/email in reason is redacted in audit).
    set_res = client.post(
        f"/cases/{case_id}/contact-preference",
        headers=l2_h,
        json={"do_not_contact": True, "reason": "Borrower called from 9822334455 requesting stop"},
    )
    assert set_res.status_code == 200
    assert set_res.json()["do_not_contact"] is True
    assert set_res.json()["do_not_contact_source"] == "MANAGER"

    detail = client.get(f"/cases/{case_id}", headers=l2_h).json()
    assert detail["borrower"]["do_not_contact"] is True
    assert detail["borrower"]["do_not_contact_source"] == "MANAGER"

    # Manager clears opt-out with reason.
    clear_res = client.post(
        f"/cases/{case_id}/contact-preference",
        headers=l2_h,
        json={"do_not_contact": False, "reason": "Borrower withdrew request at branch"},
    )
    assert clear_res.status_code == 200
    assert clear_res.json()["do_not_contact"] is False
    assert clear_res.json()["do_not_contact_source"] is None

    with db_session_factory() as session:
        audits = (
            session.query(AuditLog)
            .filter(AuditLog.action == "CONTACT_PREFERENCE_CHANGED")
            .order_by(AuditLog.id.asc())
            .all()
        )
        assert len(audits) == 2
        assert "9822334455" not in json.dumps(audits[0].details)
        assert "[REDACTED]" in audits[0].details["reason"]
        assert audits[1].details["do_not_contact"] is False


@pytest.mark.skipif(is_postgres_test_env(), reason="Legacy SQLite ALTER TABLE upgrade test")
def test_init_db_idempotently_adds_opt_out_columns(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_opt_out.db"
    engine = create_engine_for_url(f"sqlite:///{db_file.as_posix()}")
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE borrowers (id INTEGER PRIMARY KEY, full_name VARCHAR(160) NOT NULL, "
                    "phone TEXT NOT NULL, email TEXT, address TEXT, city VARCHAR(100) NOT NULL, "
                    "state VARCHAR(100) NOT NULL, pin_code VARCHAR(16) NOT NULL, "
                    "preferred_language VARCHAR(16) NOT NULL DEFAULT 'en')"
                )
            )
        init_db(engine)
        init_db(engine)
        cols = {col["name"] for col in inspect(engine).get_columns("borrowers")}
        assert {"phone_hash", "do_not_contact", "do_not_contact_at", "do_not_contact_source"} <= cols
    finally:
        engine.dispose()
