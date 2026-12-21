"""Tests for Module 9A central API-level role-based masking policy."""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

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
from app.models.enums import DisputeReasonCode, UserRole  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.promises import check_promises, create_promise  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-masking-policy"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-masking-policy"

PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

RAW_ACCOUNTS = [f"DEMO-ACC-{idx:04d}" for idx in range(1, 13)]
RAW_STREET_FRAGMENTS = ["Sadashiv Peth", "College Road", "Link Road", "MG Road"]


def assert_no_unmasked_contact_data(
    payload: Any,
    *,
    raw_accounts: list[str] | tuple[str, ...] = RAW_ACCOUNTS,
    raw_addresses: list[str] | tuple[str, ...] = RAW_STREET_FRAGMENTS,
) -> None:
    """Reusable assertion scanning response JSON for full phones, unmasked emails, addresses, and raw accounts."""
    def _check_keys(node: Any) -> None:
        if isinstance(node, dict):
            assert "account_number" not in node, f"Raw account_number key leaked in payload: {node}"
            for value in node.values():
                _check_keys(value)
        elif isinstance(node, list):
            for item in node:
                _check_keys(item)

    _check_keys(payload)
    blob = json.dumps(payload, default=str)

    phone_matches = PHONE_RE.findall(blob)
    assert not phone_matches, f"Unmasked phone number(s) found in response: {phone_matches}"

    for email in EMAIL_RE.findall(blob):
        local = email.split("@", 1)[0]
        assert local.endswith("*****"), f"Unmasked email found in response: {email}"

    for raw_acc in raw_accounts:
        assert raw_acc not in blob, f"Raw account number {raw_acc} found in response"

    for street in raw_addresses:
        assert street not in blob, f"Raw street address fragment {street!r} found in response"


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
    db_file = tmp_path / "test_masking_policy.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as session:
        exec_user = User(
            username="exec",
            password_hash=hash_password("Pass123!"),
            full_name="Executive User",
            role=UserRole.EXECUTIVE,
        )
        l1 = User(
            username="l1manager",
            password_hash=hash_password("Pass123!"),
            full_name="L1 Manager",
            role=UserRole.L1_MANAGER,
        )
        session.add_all([exec_user, l1])
        session.flush()
        l2 = User(
            username="l2manager",
            password_hash=hash_password("Pass123!"),
            full_name="L2 Manager",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
        )
        session.add(l2)
        session.flush()
        a1 = User(
            username="agent1",
            password_hash=hash_password("Pass123!"),
            full_name="Agent One",
            role=UserRole.AGENT,
            manager_id=l2.id,
            pin_codes=["411030", "411038"],
        )
        a2 = User(
            username="agent2",
            password_hash=hash_password("Pass123!"),
            full_name="Agent Two",
            role=UserRole.AGENT,
            manager_id=l2.id,
            pin_codes=["422001", "411001"],
        )
        a3 = User(
            username="agent3",
            password_hash=hash_password("Pass123!"),
            full_name="Agent Three",
            role=UserRole.AGENT,
            manager_id=l2.id,
            pin_codes=["400001", "400050", "400068", "440001", "440010"],
        )
        session.add_all([a1, a2, a3])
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


def _headers_for(db_session_factory, settings: Settings, username: str) -> dict[str, str]:
    with db_session_factory() as session:
        user = session.query(User).filter_by(username=username).one()
        token = create_access_token(
            user_id=user.id,
            role=user.role,
            settings=settings,
        )
    return {"Authorization": f"Bearer {token}"}


def test_every_borrower_endpoint_is_masked_for_every_role(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Every borrower-returning endpoint masks phone, email, address, and removes account_number for all roles."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l1_headers = _headers_for(db_session_factory, test_settings, "l1manager")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    intake_resp = client.post(
        "/cases/intake?auto_route=true",
        headers=exec_headers,
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )
    assert intake_resp.status_code == 200
    assert_no_unmasked_contact_data(intake_resp.json())

    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        ramesh_case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0001")
            .one()
        )
        ramesh_id = ramesh_case.id
        sneha_case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0002")
            .one()
        )
        sneha_id = sneha_case.id

        # Create a promise and break it so /escalations has rows.
        p = create_promise(
            session,
            case_id=ramesh_id,
            agent=agent1,
            promised_amount=Decimal("5000.00"),
            promised_date=date.today(),
            note="Test promise",
        )
        check_promises(session, now=datetime.now(timezone.utc) + timedelta(days=3))
        assert p["id"]

    # Raise a dispute on Ramesh's case so /disputes and /cases/{id}/disputes have rows.
    dispute_resp = client.post(
        f"/cases/{ramesh_id}/disputes",
        headers=agent1_headers,
        json={"reason_code": DisputeReasonCode.WRONG_AMOUNT.value, "description": "Fee check"},
    )
    assert dispute_resp.status_code in (200, 201)
    assert_no_unmasked_contact_data(dispute_resp.json())

    # Send a nudge on Sneha's case to populate contact history and payment link.
    nudge_resp = client.post(
        f"/cases/{sneha_id}/nudges",
        headers=l2_headers,
        json={"channel": "WHATSAPP", "at": "2026-12-19T10:00:00+05:30"},
    )
    assert nudge_resp.status_code == 200
    assert_no_unmasked_contact_data(nudge_resp.json())

    # Create and confirm an on-spot payment on Ramesh's case so payments & receipt endpoints have rows.
    pay_resp = client.post(
        f"/cases/{ramesh_id}/payments",
        headers={**agent1_headers, "Idempotency-Key": "mask-test-pay-1"},
        json={"amount": "1000.00", "method": "CASH"},
    )
    assert pay_resp.status_code in (200, 201)
    payment_id = pay_resp.json()["payment_id"]
    gw_ref = pay_resp.json()["gateway_reference"]
    assert_no_unmasked_contact_data(pay_resp.json())

    gw_resp = client.post(
        "/mock-gateway/pay",
        json={"gateway_reference": gw_ref, "outcome": "SUCCESS"},
    )
    assert gw_resp.status_code == 200
    assert_no_unmasked_contact_data(gw_resp.json())

    role_headers = {
        "AGENT": agent1_headers,
        "L2_MANAGER": l2_headers,
        "L1_MANAGER": l1_headers,
        "EXECUTIVE": exec_headers,
    }

    for role_name, headers in role_headers.items():
        endpoints = [
            "/cases",
            f"/cases/{ramesh_id}",
            f"/cases/{ramesh_id}/timeline",
            f"/cases/{ramesh_id}/payments",
            f"/payments/{payment_id}/receipt",
            f"/cases/{ramesh_id}/promises",
            f"/cases/{ramesh_id}/disputes",
            "/promises",
            "/disputes",
        ]
        if role_name != "AGENT":
            endpoints.extend([
                "/escalations",
                f"/cases/{sneha_id}/contact-attempts",
                "/dashboard/summary",
                "/dashboard/activity",
                "/dashboard/map-cases",
            ])
        for url in endpoints:
            resp = client.get(url, headers=headers)
            assert resp.status_code == 200, f"{role_name} GET {url} returned {resp.status_code}: {resp.text}"
            assert_no_unmasked_contact_data(resp.json())

        # Manager and agent detail responses must mask email and address identically.
        detail = client.get(f"/cases/{ramesh_id}", headers=headers).json()
        assert detail["borrower"]["phone"] == "98XXXXX210"
        assert detail["borrower"]["email"] == "r*****@demo.invalid"
        assert detail["borrower"]["address"] == "Pune, 411030"
        assert detail["account"]["masked_account"] == "XXXX-0001"


def test_mask_account_shows_last_four_alphanumeric_only() -> None:
    """Accounts with hyphens near the end never emit double hyphens (e.g. DEMO-M9B-H12 -> XXXX-BH12)."""
    from app.utils.masking import mask_account

    assert mask_account("DEMO-M9B-H12") == "XXXX-BH12"
    assert mask_account("DEMO-ACC-0001") == "XXXX-0001"
    assert mask_account("DEMO-12") == "XXXX-MO12"
    assert mask_account("A-B") == "XXXX-AB"
    assert mask_account("12") == "XXXX-12"
    assert mask_account("XXXX-BH12") == "XXXX-BH12"
    assert mask_account("---") == "XXXX"
    assert mask_account("") == "XXXX"
    assert mask_account(None) == "XXXX"

