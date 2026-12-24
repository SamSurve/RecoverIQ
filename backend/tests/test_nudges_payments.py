"""Comprehensive tests for Module 6 digital nudges, payment links, webhooks, and receipts."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine  # noqa: E402
from app.core.database import get_db, init_db, utc_now  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.engagement import ContactAttempt, Payment, PaymentLink  # noqa: E402
from app.models.enums import (  # noqa: E402
    CaseChannel,
    CaseStatus,
    ContactChannel,
    ContactStatus,
    PaymentMode,
    PaymentStatus,
)
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.nudge_templates import COMPANY_NAME_PLACEHOLDER, OPT_OUT_LINE  # noqa: E402
from app.services.payments import sign_webhook_payload  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module6-only"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-module6-hmac"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="development",
        secret_key=TEST_SECRET,
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
        public_app_url="http://localhost:5173",
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_path = tmp_path / "test_module6.db"
    engine = create_test_engine(db_path)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        seed_users(session, password="TestPassword@123")
    yield factory
    engine.dispose()


@pytest.fixture()
def client(db_session_factory, test_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    def _override_get_db():
        with db_session_factory() as session:
            yield session

    app_main.app.dependency_overrides[get_db] = _override_get_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app_main.app) as test_client:
        yield test_client
    app_main.app.dependency_overrides.clear()


def _headers_for(db_session_factory, test_settings: Settings, username: str) -> dict[str, str]:
    with db_session_factory() as session:
        user = session.query(User).filter_by(username=username).one()
        token = create_access_token(user_id=user.id, role=user.role, settings=test_settings)
    return {"Authorization": f"Bearer {token}"}


def _seed_routed_cases(client: TestClient, exec_headers: dict[str, str]) -> None:
    resp = client.post(
        "/cases/intake?auto_route=true",
        headers=exec_headers,
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )
    assert resp.status_code == 200


def _case_id(db_session_factory, account_number: str) -> int:
    with db_session_factory() as session:
        case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == account_number)
            .one()
        )
        return case.id


def _assert_clean_audit_chain(db_session_factory, forbidden_values: list[str]) -> set[str]:
    with db_session_factory() as session:
        valid, broken_id = verify_audit_chain(session)
        assert valid is True, f"Audit chain broken at id={broken_id}"
        rows = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        actions = {row.action for row in rows}
        for row in rows:
            blob = json.dumps(row.details or {})
            for value in forbidden_values:
                if value:
                    assert value not in blob, f"Sensitive value leaked into {row.action}: {value}"
        return actions


def test_production_requires_webhook_secret_and_disables_demo_controls(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Production refuses to start without GATEWAY_WEBHOOK_SECRET and disables `at` + mock gateway."""
    with pytest.raises(ValueError, match="GATEWAY_WEBHOOK_SECRET"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key=TEST_SECRET,
            gateway_webhook_secret="",
        )

    prod_settings = Settings(
        _env_file=None,
        environment="production",
        secret_key=TEST_SECRET,
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
    )
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    def _override_get_db():
        with db_session_factory() as session:
            yield session

    app_main.app.dependency_overrides[get_db] = _override_get_db
    app_main.app.dependency_overrides[get_settings] = lambda: prod_settings
    try:
        with TestClient(app_main.app) as prod_client:
            exec_headers = _headers_for(db_session_factory, prod_settings, "exec")
            _seed_routed_cases(prod_client, exec_headers)
            sneha_id = _case_id(db_session_factory, "DEMO-ACC-0002")

            override_resp = prod_client.post(
                f"/cases/{sneha_id}/nudges",
                headers=exec_headers,
                json={"at": "2026-12-19T21:00:00+05:30"},
            )
            assert override_resp.status_code == 403

            mock_gw_resp = prod_client.post(
                "/mock-gateway/pay",
                json={"gateway_reference": "MOCK-GW-NONE", "outcome": "SUCCESS"},
            )
            assert mock_gw_resp.status_code == 404
    finally:
        app_main.app.dependency_overrides.clear()


def test_quiet_hours_ist_block_and_morning_send_and_template(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """9 PM IST (15:30 UTC) is blocked; 10 AM IST sends fair-practice mock nudge with payment link."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    _seed_routed_cases(client, exec_headers)
    sneha_id = _case_id(db_session_factory, "DEMO-ACC-0002")

    # Verify Sneha is routed DIGITAL.
    with db_session_factory() as session:
        sneha = session.get(Case, sneha_id)
        assert sneha is not None and sneha.channel == CaseChannel.DIGITAL

    # Agents cannot trigger nudges.
    assert client.post(f"/cases/{sneha_id}/nudges", headers=agent1_headers, json={}).status_code == 403

    # 15:30 UTC == 21:00 IST (inside 20:00-08:00 Asia/Kolkata quiet hours).
    blocked = client.post(
        f"/cases/{sneha_id}/nudges",
        headers=l2_headers,
        json={"at": "2026-12-19T15:30:00Z"},
    )
    assert blocked.status_code == 200
    blocked_body = blocked.json()
    assert blocked_body["status"] == ContactStatus.BLOCKED_QUIET_HOURS.value
    assert blocked_body["payment_link"] is None
    assert "quiet hours" in blocked_body["reason"].lower()
    assert "Asia/Kolkata" in blocked_body["reason"]

    # 10:00 IST sends via default first channel WHATSAPP and creates a payment link.
    sent = client.post(
        f"/cases/{sneha_id}/nudges",
        headers=l2_headers,
        json={"at": "2026-12-19T10:00:00+05:30"},
    )
    assert sent.status_code == 200
    sent_body = sent.json()
    assert sent_body["status"] == ContactStatus.SENT.value
    assert sent_body["channel"] == ContactChannel.WHATSAPP.value
    assert sent_body["is_mock"] is True
    token = sent_body["payment_link"]["token"]
    assert token

    # Verify stored message obeys fair-practice tone and template rules.
    with db_session_factory() as session:
        attempts = (
            session.query(ContactAttempt)
            .filter_by(case_id=sneha_id)
            .order_by(ContactAttempt.id.asc())
            .all()
        )
        assert len(attempts) == 2
        assert attempts[0].status == ContactStatus.BLOCKED_QUIET_HOURS
        assert attempts[1].status == ContactStatus.SENT
        msg = attempts[1].message or ""
        assert attempts[1].language == "mr"
        assert "Sneha" in msg
        assert "6,500.00" in msg
        assert f"/pay/{token}" in msg
        assert COMPANY_NAME_PLACEHOLDER in msg
        assert "STOP" in msg
        assert "डिजिटल स्मरणपत्रे बंद करण्यासाठी STOP असे उत्तर द्या." in msg
        for pressure_word in ("legal action", "arrest", "seize", "blacklist", "final warning", "immediately"):
            assert pressure_word not in msg.lower()

    # Contact attempts endpoint includes both blocked and sent rows.
    history = client.get(f"/cases/{sneha_id}/contact-attempts", headers=l2_headers)
    assert history.status_code == 200
    statuses = {item["status"] for item in history.json()["items"]}
    assert statuses == {ContactStatus.SENT.value, ContactStatus.BLOCKED_QUIET_HOURS.value}

    actions = _assert_clean_audit_chain(
        db_session_factory,
        [
            "Sneha Kulkarni",
            "9822011223",
            "sneha.kulkarni@demo.invalid",
            "45 College Road",
            "DEMO-ACC-0002",
            token,
            OPT_OUT_LINE,
        ],
    )
    assert {"NUDGE_BLOCKED", "NUDGE_SENT", "PAYMENT_LINK_CREATED"}.issubset(actions)


def test_frequency_cap_skips_paid_and_batch_run(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Weekly frequency cap blocks 4th SENT attempt; PAID/missing-phone cases skip cleanly."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")

    _seed_routed_cases(client, exec_headers)
    sneha_id = _case_id(db_session_factory, "DEMO-ACC-0002")

    # 3 SENT nudges within 7 days succeed; 4th is blocked by frequency cap (default cap = 3).
    for day_offset, ch in ((0, "WHATSAPP"), (1, "SMS"), (2, "EMAIL")):
        ts = f"2026-12-{17 + day_offset:02d}T10:00:00+05:30"
        resp = client.post(
            f"/cases/{sneha_id}/nudges",
            headers=l2_headers,
            json={"channel": ch, "at": ts},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == ContactStatus.SENT.value

    capped = client.post(
        f"/cases/{sneha_id}/nudges",
        headers=l2_headers,
        json={"at": "2026-12-19T11:00:00+05:30"},
    )
    assert capped.status_code == 200
    assert capped.json()["status"] == ContactStatus.BLOCKED_FREQUENCY_CAP.value
    assert capped.json()["payment_link"] is None
    assert "frequency cap" in capped.json()["reason"].lower()

    # Batch run nudges all visible DIGITAL cases (Sneha hits cap, other digital cases send).
    batch = client.post(
        "/nudges/run",
        headers=l2_headers,
        json={"at": "2026-12-19T11:05:00+05:30"},
    )
    assert batch.status_code == 200
    batch_body = batch.json()
    assert batch_body["evaluated"] >= 2
    assert batch_body["blocked_frequency_cap"] >= 1
    assert batch_body["sent"] >= 1

    # Mark Sneha PAID using a real CONFIRMED payment row and confirm nudges are skipped.
    with db_session_factory() as session:
        case = session.get(Case, sneha_id)
        assert case is not None
        p = Payment(
            case_id=sneha_id,
            amount=Decimal("6500.00"),
            mode=PaymentMode.LINK,
            idempotency_key="seed-paid-sneha",
            gateway_reference="GW-SEED-PAID",
            status=PaymentStatus.CONFIRMED,
            confirmed_at=utc_now(),
        )
        session.add(p)
        session.flush()
        case.status = CaseStatus.PAID
        session.commit()

    paid_nudge = client.post(
        f"/cases/{sneha_id}/nudges",
        headers=l2_headers,
        json={"at": "2026-12-28T10:00:00+05:30"},
    )
    assert paid_nudge.status_code == 200
    assert paid_nudge.json()["status"] == "SKIPPED"
    assert paid_nudge.json()["payment_link"] is None

    # Missing phone borrower skips without creating a payment link.
    with db_session_factory() as session:
        b = Borrower(
            full_name="No Phone",
            phone="",
            email="nophone@demo.invalid",
            city="Pune",
            state="Maharashtra",
            pin_code="411030",
        )
        session.add(b)
        session.flush()
        acc = LoanAccount(
            account_number="DEMO-NO-PHONE",
            borrower_id=b.id,
            loan_amount=Decimal("50000.00"),
            emi_amount=Decimal("2500.00"),
            overdue_amount=Decimal("2500.00"),
            missed_emis=1,
            dpd=10,
        )
        session.add(acc)
        session.flush()
        c = Case(account_id=acc.id, status=CaseStatus.NEW, channel=CaseChannel.DIGITAL, risk_score=20)
        session.add(c)
        session.commit()
        no_phone_id = c.id

    skip_phone = client.post(
        f"/cases/{no_phone_id}/nudges",
        headers=l2_headers,
        json={"at": "2026-12-19T10:00:00+05:30"},
    )
    assert skip_phone.status_code == 200
    assert skip_phone.json()["status"] == "SKIPPED"
    assert "phone" in skip_phone.json()["reason"].lower()


def test_public_link_privacy_invalid_tokens_and_idempotency(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Public link leaks zero PII; unknown/expired/used share generic 404; idempotency deduplicates."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")

    _seed_routed_cases(client, exec_headers)
    sneha_id = _case_id(db_session_factory, "DEMO-ACC-0002")

    daytime_ist = (
        datetime.now(ZoneInfo("Asia/Kolkata"))
        .replace(hour=10, minute=0, second=0, microsecond=0)
        .isoformat()
    )
    nudge = client.post(
        f"/cases/{sneha_id}/nudges",
        headers=l2_headers,
        json={"at": daytime_ist},
    )
    token = nudge.json()["payment_link"]["token"]

    # Public preview with NO Authorization header returns first name only and no PII.
    preview = client.get(f"/pay/{token}")
    assert preview.status_code == 200
    body = preview.json()
    assert body["first_name"] == "Sneha"
    assert Decimal(str(body["amount_due"])) == Decimal("6500.00")
    assert body["is_mock"] is True
    blob = json.dumps(body)
    for forbidden in ("Kulkarni", "9822011223", "sneha.kulkarni@demo.invalid", "College Road", "DEMO-ACC-0002"):
        assert forbidden not in blob

    # Unknown, expired, and used tokens return identical generic 404 message.
    unknown_resp = client.get("/pay/does-not-exist-token")
    assert unknown_resp.status_code == 404

    with db_session_factory() as session:
        expired_link = PaymentLink(
            case_id=sneha_id,
            token="expired-demo-token",
            expires_at=utc_now() - timedelta(hours=1),
        )
        used_link = PaymentLink(
            case_id=sneha_id,
            token="used-demo-token",
            expires_at=utc_now() + timedelta(hours=24),
            used_at=utc_now(),
        )
        session.add_all([expired_link, used_link])
        session.commit()

    expired_resp = client.get("/pay/expired-demo-token")
    used_resp = client.get("/pay/used-demo-token")
    assert expired_resp.status_code == 404
    assert used_resp.status_code == 404
    assert unknown_resp.json()["detail"] == expired_resp.json()["detail"] == used_resp.json()["detail"]

    # Amount bounds validation.
    assert client.post(f"/pay/{token}/initiate", json={"amount": "0"}).status_code == 422
    assert client.post(f"/pay/{token}/initiate", json={"amount": "99999.00"}).status_code == 400

    # Same Idempotency-Key never creates two payments.
    first_init = client.post(
        f"/pay/{token}/initiate",
        headers={"Idempotency-Key": "sneha-idem-001"},
        json={"amount": "6500.00"},
    )
    second_init = client.post(
        f"/pay/{token}/initiate",
        headers={"Idempotency-Key": "sneha-idem-001"},
        json={"amount": "6500.00"},
    )
    assert first_init.status_code == 200
    assert second_init.status_code == 200
    assert first_init.json()["payment_id"] == second_init.json()["payment_id"]
    assert first_init.json()["gateway_reference"] == second_init.json()["gateway_reference"]
    assert first_init.json()["status"] == PaymentStatus.INITIATED.value

    with db_session_factory() as session:
        assert session.query(Payment).filter_by(case_id=sneha_id).count() == 1


def test_webhook_security_confirmation_duplicate_mismatch_partial_and_failed(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Exercise HMAC rejection, mismatch, FAILED, partial payment, full confirmation, and duplicate."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")

    _seed_routed_cases(client, exec_headers)
    sneha_id = _case_id(db_session_factory, "DEMO-ACC-0002")

    daytime_ist = (
        datetime.now(ZoneInfo("Asia/Kolkata"))
        .replace(hour=10, minute=0, second=0, microsecond=0)
        .isoformat()
    )
    nudge = client.post(
        f"/cases/{sneha_id}/nudges",
        headers=l2_headers,
        json={"at": daytime_ist},
    )
    token = nudge.json()["payment_link"]["token"]

    # 1) Initiate partial payment of Rs 2,500.00
    init_partial = client.post(
        f"/pay/{token}/initiate",
        headers={"Idempotency-Key": "sneha-partial-1"},
        json={"amount": "2500.00"},
    )
    assert init_partial.status_code == 200
    gw_ref_1 = init_partial.json()["gateway_reference"]
    pay_id_1 = init_partial.json()["payment_id"]

    raw_event = json.dumps(
        {"gateway_reference": gw_ref_1, "outcome": "SUCCESS", "amount": "2500.00"},
        separators=(",", ":"),
    ).encode("utf-8")

    # Missing signature -> 401, nothing changes.
    no_sig = client.post("/webhooks/gateway", content=raw_event, headers={"Content-Type": "application/json"})
    assert no_sig.status_code == 401

    # Bad signature -> 401, nothing changes.
    bad_sig = client.post(
        "/webhooks/gateway",
        content=raw_event,
        headers={"Content-Type": "application/json", "X-Gateway-Signature": "deadbeef" * 8},
    )
    assert bad_sig.status_code == 401

    with db_session_factory() as session:
        assert session.get(Case, sneha_id).status == CaseStatus.NEW
        assert session.get(Payment, pay_id_1).status == PaymentStatus.INITIATED

    # Amount mismatch via mock gateway -> 400, nothing changes.
    mismatch = client.post(
        "/mock-gateway/pay",
        json={"gateway_reference": gw_ref_1, "outcome": "SUCCESS", "amount": "100.00"},
    )
    assert mismatch.status_code == 200
    assert mismatch.json()["webhook_status_code"] == 400
    with db_session_factory() as session:
        assert session.get(Payment, pay_id_1).status == PaymentStatus.INITIATED

    # Confirm partial Rs 2,500.00 via mock gateway -> case stays open, link still usable.
    partial_ok = client.post(
        "/mock-gateway/pay",
        json={"gateway_reference": gw_ref_1, "outcome": "SUCCESS"},
    )
    assert partial_ok.status_code == 200
    assert partial_ok.json()["webhook_status_code"] == 200
    wh = partial_ok.json()["webhook_response"]
    assert wh["status"] == PaymentStatus.CONFIRMED.value
    assert wh["case_status"] == CaseStatus.NEW.value
    assert wh["amount_due"] == "4000.00"
    assert wh["payment_summary"] == "PARTIALLY_PAID"

    # Link is STILL usable for remaining Rs 4,000.00.
    preview_after_partial = client.get(f"/pay/{token}")
    assert preview_after_partial.status_code == 200
    assert Decimal(str(preview_after_partial.json()["amount_due"])) == Decimal("4000.00")

    # 2) Initiate a FAILED attempt for Rs 4,000.00 -> case unchanged, link stays active.
    init_fail = client.post(
        f"/pay/{token}/initiate",
        headers={"Idempotency-Key": "sneha-fail-2"},
        json={"amount": "4000.00"},
    )
    assert init_fail.status_code == 200
    gw_ref_fail = init_fail.json()["gateway_reference"]
    pay_id_fail = init_fail.json()["payment_id"]

    fail_res = client.post(
        "/mock-gateway/pay",
        json={"gateway_reference": gw_ref_fail, "outcome": "FAILED"},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["webhook_response"]["status"] == PaymentStatus.FAILED.value
    with db_session_factory() as session:
        assert session.get(Payment, pay_id_fail).status == PaymentStatus.FAILED
        assert session.get(Case, sneha_id).status == CaseStatus.NEW

    # 3) Retry and confirm remaining Rs 4,000.00 -> case becomes PAID, link marked used_at.
    init_final = client.post(
        f"/pay/{token}/initiate",
        headers={"Idempotency-Key": "sneha-final-3"},
        json={"amount": "4000.00"},
    )
    assert init_final.status_code == 200
    gw_ref_final = init_final.json()["gateway_reference"]
    pay_id_final = init_final.json()["payment_id"]

    final_ok = client.post(
        "/mock-gateway/pay",
        json={"gateway_reference": gw_ref_final, "outcome": "SUCCESS"},
    )
    assert final_ok.status_code == 200
    assert final_ok.json()["webhook_status_code"] == 200
    final_wh = final_ok.json()["webhook_response"]
    assert final_wh["status"] == PaymentStatus.CONFIRMED.value
    assert final_wh["case_status"] == CaseStatus.PAID.value
    assert final_wh["amount_due"] == "0.00"
    assert final_wh["payment_summary"] == "PAID"

    # Public preview is now generic 404 (used), while receipt endpoint works!
    assert client.get(f"/pay/{token}").status_code == 404
    receipt = client.get(f"/pay/{token}/receipt")
    assert receipt.status_code == 200
    receipt_body = receipt.json()
    assert receipt_body["masked_account"] == "XXXX-0002"
    assert "DEMO-ACC-0002" not in json.dumps(receipt_body)
    assert "MOCK" in receipt_body["label"]
    assert Decimal(str(receipt_body["amount"])) == Decimal("4000.00")

    # Duplicate signed webhook returns 200 and changes nothing.
    dup_body = json.dumps(
        {"gateway_reference": gw_ref_final, "outcome": "SUCCESS", "amount": "4000.00"},
        separators=(",", ":"),
    ).encode("utf-8")
    dup_sig = sign_webhook_payload(dup_body, TEST_WEBHOOK_SECRET)
    with db_session_factory() as session:
        receipt_count_before = (
            session.query(AuditLog).filter_by(action="RECEIPT_ISSUED").count()
        )
        attempt_count_before = (
            session.query(ContactAttempt).filter_by(case_id=sneha_id).count()
        )

    dup_resp = client.post(
        "/webhooks/gateway",
        content=dup_body,
        headers={"Content-Type": "application/json", "X-Gateway-Signature": dup_sig},
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["status"] == "DUPLICATE_IGNORED"

    with db_session_factory() as session:
        assert session.query(AuditLog).filter_by(action="RECEIPT_ISSUED").count() == receipt_count_before
        assert session.query(ContactAttempt).filter_by(case_id=sneha_id).count() == attempt_count_before
        assert session.get(Payment, pay_id_final).status == PaymentStatus.CONFIRMED

    # Verify manager receipt endpoint and complete hash-chained audit trail with no PII.
    mgr_receipt = client.get(f"/payments/{pay_id_final}/receipt", headers=l2_headers)
    assert mgr_receipt.status_code == 200
    assert mgr_receipt.json()["masked_account"] == "XXXX-0002"

    actions = _assert_clean_audit_chain(
        db_session_factory,
        [
            "Sneha Kulkarni",
            "9822011223",
            "sneha.kulkarni@demo.invalid",
            "45 College Road",
            "DEMO-ACC-0002",
            token,
        ],
    )
    assert {
        "PAYMENT_LINK_CREATED",
        "PAYMENT_INITIATED",
        "PAYMENT_CONFIRMED",
        "PAYMENT_FAILED",
        "WEBHOOK_REJECTED",
        "DUPLICATE_WEBHOOK_IGNORED",
        "RECEIPT_ISSUED",
    }.issubset(actions)


def test_agent_on_spot_payment_ownership_and_contact_token_redaction(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Agent can collect only on own cases with Idempotency-Key; tokens are redacted for AGENT."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")  # agent1
    priya_id = _case_id(db_session_factory, "DEMO-ACC-0004")  # agent2

    # Missing Idempotency-Key -> 400.
    missing_key = client.post(
        f"/cases/{ramesh_id}/payments",
        headers=agent1_headers,
        json={"amount": "48000.00"},
    )
    assert missing_key.status_code == 400

    # Other agent and manager forbidden (403).
    assert (
        client.post(
            f"/cases/{priya_id}/payments",
            headers={**agent1_headers, "Idempotency-Key": "cross-agent-1"},
            json={"amount": "1000.00"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/cases/{ramesh_id}/payments",
            headers={**l2_headers, "Idempotency-Key": "mgr-blocked-1"},
            json={"amount": "1000.00"},
        ).status_code
        == 403
    )

    # Initiate ON_SPOT payment for Ramesh with idempotency.
    p1 = client.post(
        f"/cases/{ramesh_id}/payments",
        headers={**agent1_headers, "Idempotency-Key": "ramesh-spot-001"},
        json={"amount": "48000.00"},
    )
    p2 = client.post(
        f"/cases/{ramesh_id}/payments",
        headers={**agent1_headers, "Idempotency-Key": "ramesh-spot-001"},
        json={"amount": "48000.00"},
    )
    assert p1.status_code == 200
    assert p2.status_code == 200
    assert p1.json()["payment_id"] == p2.json()["payment_id"]
    assert p1.json()["mode"] == PaymentMode.ON_SPOT.value
    assert p1.json()["status"] == PaymentStatus.INITIATED.value

    payment_id = p1.json()["payment_id"]
    gw_ref = p1.json()["gateway_reference"]

    # Case is NOT PAID before webhook confirmation; receipt returns 409.
    assert client.get(f"/cases/{ramesh_id}", headers=agent1_headers).json()["status"] != CaseStatus.PAID.value
    assert client.get(f"/payments/{payment_id}/receipt", headers=agent1_headers).status_code == 409
    assert client.get(f"/payments/{payment_id}", headers=agent2_headers).status_code == 403

    # Reusing same key on a different case returns 409.
    reuse_other = client.post(
        f"/cases/{priya_id}/payments",
        headers={**agent2_headers, "Idempotency-Key": "ramesh-spot-001"},
        json={"amount": "1000.00"},
    )
    assert reuse_other.status_code == 409

    # Confirm via mock gateway -> Ramesh becomes PAID, receipt available, masked email/address preserved.
    gw = client.post("/mock-gateway/pay", json={"gateway_reference": gw_ref, "outcome": "SUCCESS"})
    assert gw.status_code == 200
    assert gw.json()["webhook_response"]["case_status"] == CaseStatus.PAID.value

    ramesh_detail = client.get(f"/cases/{ramesh_id}", headers=agent1_headers).json()
    assert ramesh_detail["status"] == CaseStatus.PAID.value
    assert Decimal(str(ramesh_detail["amount_due"])) == Decimal("0.00")
    assert ramesh_detail["borrower"]["email"] == "r*****@demo.invalid"
    assert ramesh_detail["borrower"]["address"] == "Pune, 411030"

    receipt = client.get(f"/payments/{payment_id}/receipt", headers=agent1_headers)
    assert receipt.status_code == 200
    assert receipt.json()["masked_account"] == "XXXX-0001"
    assert client.get(f"/payments/{payment_id}/receipt", headers=agent2_headers).status_code == 403

    # Verify raw payment link tokens in contact attempts are redacted for AGENT.
    nudge = client.post(
        f"/cases/{ramesh_id}/nudges",
        headers=l2_headers,
        json={"at": "2026-12-19T10:00:00+05:30"},
    )
    assert nudge.status_code == 200
    assert nudge.json()["status"] == "SKIPPED"  # already PAID

    with db_session_factory() as session:
        link = PaymentLink(
            case_id=ramesh_id,
            token="secret-agent-redaction-token",
            expires_at=utc_now() + timedelta(hours=24),
        )
        session.add(link)
        session.add(
            ContactAttempt(
                case_id=ramesh_id,
                channel=ContactChannel.WHATSAPP,
                status=ContactStatus.SENT,
                message="[MOCK WHATSAPP] Pay at http://localhost:5173/pay/secret-agent-redaction-token",
                sent_at=utc_now(),
            )
        )
        session.commit()

    agent_attempts = client.get(f"/cases/{ramesh_id}/contact-attempts", headers=agent1_headers)
    assert agent_attempts.status_code == 200
    assert "secret-agent-redaction-token" not in json.dumps(agent_attempts.json())
    assert "/pay/[REDACTED]" in json.dumps(agent_attempts.json())

    mgr_attempts = client.get(f"/cases/{ramesh_id}/contact-attempts", headers=l2_headers)
    assert mgr_attempts.status_code == 200
    assert "secret-agent-redaction-token" in json.dumps(mgr_attempts.json())

    _assert_clean_audit_chain(
        db_session_factory,
        [
            "Ramesh Patil",
            "9876543210",
            "ramesh.patil@demo.invalid",
            "12 Sadashiv Peth",
            "DEMO-ACC-0001",
            "secret-agent-redaction-token",
        ],
    )
