"""Comprehensive tests for Module 7 promises-to-pay, broken-promise escalations, and disputes."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine, is_postgres_test_env  # noqa: E402
from app.core.database import create_engine_for_url, get_db, init_db, utc_now  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case, RiskScore  # noqa: E402
from app.models.engagement import ContactAttempt, Dispute, Payment, Promise  # noqa: E402
from app.models.enums import (  # noqa: E402
    CaseStatus,
    ContactChannel,
    ContactStatus,
    DisputeStatus,
    PaymentMode,
    PaymentStatus,
    PromiseStatus,
    UserRole,
)
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module7-only"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-module7-hmac"
IST = ZoneInfo("Asia/Kolkata")


def _ist_today() -> date:
    return utc_now().astimezone(IST).date()


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        secret_key=TEST_SECRET,
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
        public_app_url="http://localhost:5173",
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_path = tmp_path / "test_module7.db"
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


def _assert_clean_audit_chain(db_session_factory, forbidden: list[str]) -> set[str]:
    with db_session_factory() as session:
        valid, broken_id = verify_audit_chain(session)
        assert valid is True, f"Audit chain broken at id={broken_id}"
        rows = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        for row in rows:
            blob = json.dumps(row.details or {})
            for value in forbidden:
                if value:
                    assert value not in blob, f"Sensitive value leaked in {row.action}: {value}"
        return {row.action for row in rows}


def test_promise_validation_ownership_single_open_and_cancel(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Validate promise dates/amounts, ownership, one-OPEN-per-case rule, and cancellation."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")  # agent1, Rs 48,000
    today = _ist_today()

    valid_payload = {
        "promised_date": (today + timedelta(days=3)).isoformat(),
        "promised_amount": "20000.00",
        "note": "Private borrower note for field visit",
    }

    # Only the assigned agent can create a promise.
    assert client.post(f"/cases/{ramesh_id}/promises", headers=l2_headers, json=valid_payload).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/promises", headers=agent2_headers, json=valid_payload).status_code == 403

    # Past date, beyond promise_max_days (14), zero amount, and amount > due all fail.
    assert (
        client.post(
            f"/cases/{ramesh_id}/promises",
            headers=agent1_headers,
            json={**valid_payload, "promised_date": (today - timedelta(days=1)).isoformat()},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/cases/{ramesh_id}/promises",
            headers=agent1_headers,
            json={**valid_payload, "promised_date": (today + timedelta(days=15)).isoformat()},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/cases/{ramesh_id}/promises",
            headers=agent1_headers,
            json={**valid_payload, "promised_amount": "0"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/cases/{ramesh_id}/promises",
            headers=agent1_headers,
            json={**valid_payload, "promised_amount": "50000.00"},
        ).status_code
        == 400
    )

    # Create valid promise -> status becomes PROMISE_MADE.
    created = client.post(f"/cases/{ramesh_id}/promises", headers=agent1_headers, json=valid_payload)
    assert created.status_code == 200
    p1 = created.json()
    assert p1["status"] == PromiseStatus.OPEN.value
    assert p1["case_status"] == CaseStatus.PROMISE_MADE.value
    assert Decimal(str(p1["promised_amount"])) == Decimal("20000.00")

    # Second OPEN promise is rejected clearly until the first is cancelled.
    dup = client.post(f"/cases/{ramesh_id}/promises", headers=agent1_headers, json=valid_payload)
    assert dup.status_code == 409
    assert "cancel it first" in dup.json()["detail"].lower()

    # Another agent cannot cancel; blank reason fails.
    assert (
        client.post(
            f"/promises/{p1['id']}/cancel",
            headers=agent2_headers,
            json={"reason": "Wrong agent"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/promises/{p1['id']}/cancel",
            headers=agent1_headers,
            json={"reason": "   "},
        ).status_code
        == 422
    )

    # Cancel with a reason -> CANCELLED and case returns to active status (never PAID/CLOSED).
    cancelled = client.post(
        f"/promises/{p1['id']}/cancel",
        headers=agent1_headers,
        json={"reason": "Borrower requested a later date"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == PromiseStatus.CANCELLED.value
    assert cancelled.json()["case_status"] == CaseStatus.ASSIGNED.value

    # Replacement promise is now allowed.
    replaced = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={**valid_payload, "promised_date": (today + timedelta(days=5)).isoformat()},
    )
    assert replaced.status_code == 200
    assert replaced.json()["status"] == PromiseStatus.OPEN.value

    actions = _assert_clean_audit_chain(
        db_session_factory,
        ["Ramesh Patil", "9876543210", "ramesh.patil@demo.invalid", "DEMO-ACC-0001", "Private borrower note"],
    )
    assert {"PROMISE_CREATED", "PROMISE_CANCELLED"}.issubset(actions)


def test_promise_kept_by_confirmed_payment_never_marks_paid(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Partial CONFIRMED payment covering promised_amount marks promise KEPT but NOT case PAID."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")  # overdue Rs 48,000
    today = _ist_today()

    # Pre-promise confirmed payment of Rs 15,000 should NOT keep a new promise of Rs 10,000.
    with db_session_factory() as session:
        session.add(
            Payment(
                case_id=ramesh_id,
                amount=Decimal("15000.00"),
                mode=PaymentMode.ON_SPOT,
                idempotency_key="pre-promise-15k",
                gateway_reference="MOCK-PRE-15K",
                status=PaymentStatus.CONFIRMED,
                confirmed_at=utc_now() - timedelta(hours=2),
            )
        )
        session.commit()

    # Record a promise for Rs 10,000 (<= remaining Rs 33,000).
    p_resp = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={"promised_date": (today + timedelta(days=2)).isoformat(), "promised_amount": "10000.00"},
    )
    assert p_resp.status_code == 200
    promise_id = p_resp.json()["id"]

    # Checking before any new payment keeps the promise OPEN.
    check1 = client.post("/promises/check", headers=l2_headers, json={})
    assert check1.status_code == 200
    assert check1.json()["kept"] == 0
    assert check1.json()["still_open"] == 1

    # Post-promise confirmed payment covering Rs 10,000 (remaining balance Rs 23,000 still due!).
    with db_session_factory() as session:
        session.add(
            Payment(
                case_id=ramesh_id,
                amount=Decimal("10000.00"),
                mode=PaymentMode.ON_SPOT,
                idempotency_key="post-promise-10k",
                gateway_reference="MOCK-POST-10K",
                status=PaymentStatus.CONFIRMED,
                confirmed_at=utc_now() + timedelta(seconds=1),
            )
        )
        session.commit()

    check2 = client.post(
        "/promises/check",
        headers=l2_headers,
        json={"at": (datetime.now(IST) + timedelta(minutes=5)).isoformat()},
    )
    assert check2.status_code == 200
    assert check2.json()["kept"] == 1

    with db_session_factory() as session:
        promise = session.get(Promise, promise_id)
        case = session.get(Case, ramesh_id)
        assert promise is not None and promise.status == PromiseStatus.KEPT
        assert case is not None and case.status not in (CaseStatus.PAID, CaseStatus.CLOSED)
        assert case.status == CaseStatus.ASSIGNED

    actions = _assert_clean_audit_chain(
        db_session_factory,
        ["Ramesh Patil", "9876543210", "DEMO-ACC-0001"],
    )
    assert "PROMISE_KEPT" in actions


def test_broken_promise_escalation_score_rise_idempotency_and_reintake_preservation(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Broken promise past grace increments count, raises score, escalates once, and stays idempotent."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")
    today = _ist_today()

    # Check in first so status transitions IN_PROGRESS -> PROMISE_MADE -> IN_PROGRESS on break.
    visit_resp = client.post(
        f"/cases/{ramesh_id}/visits",
        headers=agent1_headers,
        json={"latitude": 18.5089, "longitude": 73.8505, "outcome": "Borrower met"},
    )
    assert visit_resp.status_code == 200

    with db_session_factory() as session:
        ramesh_case = session.get(Case, ramesh_id)
        assert ramesh_case is not None
        score_before = ramesh_case.risk_score
        broken_before = ramesh_case.account.broken_promises
        scores_count_before = session.query(RiskScore).filter_by(case_id=ramesh_id).count()
        assert broken_before == 1  # preserved from sample_cases.csv!

    target_date = today + timedelta(days=2)
    p_resp = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={"promised_date": target_date.isoformat(), "promised_amount": "48000.00"},
    )
    assert p_resp.status_code == 200
    promise_id = p_resp.json()["id"]

    # Inside the 24h grace window (next day 12:00 IST) -> still OPEN.
    in_grace = datetime.combine(target_date + timedelta(days=1), time(12, 0), tzinfo=IST)
    grace_check = client.post("/promises/check", headers=l2_headers, json={"at": in_grace.isoformat()})
    assert grace_check.status_code == 200
    assert grace_check.json()["broken"] == 0
    assert grace_check.json()["still_open"] == 1

    # Agents cannot run /promises/check.
    assert client.post("/promises/check", headers=agent1_headers, json={}).status_code == 403

    # Past grace window (target_date + 2 days 01:00 IST) -> BROKEN & escalated to l2manager.
    after_grace = datetime.combine(target_date + timedelta(days=2), time(1, 0), tzinfo=IST)
    break_check = client.post("/promises/check", headers=l2_headers, json={"at": after_grace.isoformat()})
    assert break_check.status_code == 200
    body = break_check.json()
    assert body["broken"] == 1
    assert len(body["escalations"]) == 1
    esc = body["escalations"][0]
    assert esc["case_id"] == ramesh_id
    assert esc["escalated_to_username"] == "l2manager"
    assert esc["score_after"] > score_before
    assert esc["broken_promises"] == 2
    assert esc["case_status"] == CaseStatus.IN_PROGRESS.value
    assert esc["next_action"] == "ESCALATED_TO_MANAGER"

    # Second re-check is completely idempotent (no second score row, no second increment/escalation).
    recheck = client.post("/promises/check", headers=l2_headers, json={"at": after_grace.isoformat()})
    assert recheck.status_code == 200
    assert recheck.json()["checked"] == 0
    assert recheck.json()["broken"] == 0

    with db_session_factory() as session:
        promise = session.get(Promise, promise_id)
        case = session.get(Case, ramesh_id)
        assert promise is not None and promise.status == PromiseStatus.BROKEN
        assert case is not None and case.status == CaseStatus.IN_PROGRESS
        assert case.next_action == "ESCALATED_TO_MANAGER"
        assert case.account.broken_promises == 2
        assert session.query(RiskScore).filter_by(case_id=ramesh_id).count() == scores_count_before + 1
        assert (
            session.query(AuditLog).filter_by(action="PROMISE_BROKEN", entity_id=str(promise_id)).count()
            == 1
        )
        assert (
            session.query(AuditLog).filter_by(action="PROMISE_ESCALATED", entity_id=str(ramesh_id)).count()
            == 1
        )

    # Re-uploading sample_cases.csv (which has broken_promises=1) must NOT lower count back to 1.
    _seed_routed_cases(client, exec_headers)
    with db_session_factory() as session:
        case = session.get(Case, ramesh_id)
        assert case is not None and case.account.broken_promises == 2

    # Escalations list and manager acknowledgement (never changes payment status / never PAID).
    assert client.get("/escalations", headers=agent1_headers).status_code == 403
    esc_list = client.get("/escalations", headers=l2_headers)
    assert esc_list.status_code == 200
    assert esc_list.json()["total"] == 1
    assert esc_list.json()["items"][0]["case_id"] == ramesh_id
    assert "broken promise" in esc_list.json()["items"][0]["reason"].lower()

    ack = client.post(
        f"/escalations/{ramesh_id}/acknowledge",
        headers=l2_headers,
        json={"next_action": "RE-VISIT", "note": "Schedule senior field visit within 48h"},
    )
    assert ack.status_code == 200
    assert ack.json()["next_action"] == "RE-VISIT"
    assert ack.json()["case_status"] == CaseStatus.IN_PROGRESS.value

    detail = client.get(f"/cases/{ramesh_id}", headers=agent1_headers).json()
    assert detail["next_action"] == "RE-VISIT"
    assert detail["account"]["broken_promises"] == 2
    assert detail["status"] == CaseStatus.IN_PROGRESS.value

    # Timeline includes PROMISE events.
    tl = client.get(f"/cases/{ramesh_id}/timeline", headers=agent1_headers).json()["items"]
    assert any(item["event_type"] == "PROMISE" and "recorded" in item["title"].lower() for item in tl)
    assert any(item["event_type"] == "PROMISE" and "broken" in item["title"].lower() for item in tl)

    actions = _assert_clean_audit_chain(
        db_session_factory,
        [
            "Ramesh Patil",
            "9876543210",
            "ramesh.patil@demo.invalid",
            "DEMO-ACC-0001",
            "Schedule senior field visit within 48h",
        ],
    )
    assert {"PROMISE_BROKEN", "PROMISE_ESCALATED", "ESCALATION_ACKNOWLEDGED"}.issubset(actions)


def test_escalation_falls_back_to_l1_when_agent_has_no_manager(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """When an agent has no manager_id, broken-promise escalation falls back to an active L1 manager."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l1_headers = _headers_for(db_session_factory, test_settings, "l1manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")

    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        agent1.manager_id = None
        session.commit()

    target_date = _ist_today()
    p_resp = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={"promised_date": target_date.isoformat(), "promised_amount": "10000.00"},
    )
    assert p_resp.status_code == 200

    after_grace = datetime.combine(target_date + timedelta(days=2), time(1, 0), tzinfo=IST)
    res = client.post("/promises/check", headers=exec_headers, json={"at": after_grace.isoformat()})
    assert res.status_code == 200
    assert res.json()["escalations"][0]["escalated_to_username"] == "l1manager"

    l1_esc = client.get("/escalations", headers=l1_headers)
    assert l1_esc.status_code == 200
    assert l1_esc.json()["total"] == 1


def test_disputes_block_nudges_and_resolve_rules(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Disputes are agent-raised, block nudges with stored reason, and resolve only via owner/higher manager."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l1_headers = _headers_for(db_session_factory, test_settings, "l1manager")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")

    # Add a peer L2 manager with no ownership over agent1.
    with db_session_factory() as session:
        l1 = session.query(User).filter_by(username="l1manager").one()
        peer_l2 = User(
            username="l2peer",
            password_hash=hash_password("Test@123", iterations=1000),
            full_name="Peer L2",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
            pin_codes=["440001"],
            is_active=True,
        )
        session.add(peer_l2)
        session.commit()
    peer_l2_headers = _headers_for(db_session_factory, test_settings, "l2peer")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")

    # Invalid reason code rejected.
    bad_code = client.post(
        f"/cases/{ramesh_id}/disputes",
        headers=agent1_headers,
        json={"reason_code": "MADE_UP", "description": "Testing invalid code"},
    )
    assert bad_code.status_code == 422

    # Managers and other agents cannot raise disputes.
    valid_dispute = {
        "reason_code": "WRONG_AMOUNT",
        "description": "Borrower claims late fee was waived in branch email",
    }
    assert client.post(f"/cases/{ramesh_id}/disputes", headers=l2_headers, json=valid_dispute).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/disputes", headers=agent2_headers, json=valid_dispute).status_code == 403

    created = client.post(f"/cases/{ramesh_id}/disputes", headers=agent1_headers, json=valid_dispute)
    assert created.status_code == 200
    d1 = created.json()
    assert d1["status"] == DisputeStatus.OPEN.value
    assert d1["owner_username"] == "l2manager"
    assert d1["case_status"] == CaseStatus.DISPUTED.value

    # While DISPUTED, nudges are skipped with a stored ContactStatus.SKIPPED reason.
    nudge = client.post(
        f"/cases/{ramesh_id}/nudges",
        headers=l2_headers,
        json={"at": "2026-12-20T10:00:00+05:30"},
    )
    assert nudge.status_code == 200
    assert nudge.json()["status"] == "SKIPPED"
    assert "dispute" in nudge.json()["reason"].lower()

    with db_session_factory() as session:
        skip_row = (
            session.query(ContactAttempt)
            .filter_by(case_id=ramesh_id, status=ContactStatus.SKIPPED)
            .one()
        )
        assert "dispute" in (skip_row.message or "").lower()

    # Agents and peer L2 manager cannot resolve.
    assert (
        client.post(
            f"/disputes/{d1['id']}/resolve",
            headers=agent1_headers,
            json={"outcome": "CONTINUE_COLLECTION"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/disputes/{d1['id']}/resolve",
            headers=peer_l2_headers,
            json={"outcome": "CONTINUE_COLLECTION"},
        ).status_code
        == 403
    )

    # ADJUSTMENT_REQUIRED requires a note and keeps case DISPUTED.
    missing_note = client.post(
        f"/disputes/{d1['id']}/resolve",
        headers=l2_headers,
        json={"outcome": "ADJUSTMENT_REQUIRED"},
    )
    assert missing_note.status_code == 400

    adj = client.post(
        f"/disputes/{d1['id']}/resolve",
        headers=l2_headers,
        json={"outcome": "ADJUSTMENT_REQUIRED", "note": "Forward fee waiver check to bank ops"},
    )
    assert adj.status_code == 200
    assert adj.json()["status"] == DisputeStatus.RESOLVED.value
    assert adj.json()["case_status"] == CaseStatus.DISPUTED.value

    # Raise a second dispute and resolve as higher manager (l1manager) -> CONTINUE_COLLECTION -> IN_PROGRESS.
    d2 = client.post(
        f"/cases/{ramesh_id}/disputes",
        headers=agent1_headers,
        json={"reason_code": "HARDSHIP", "description": "Temporary medical expense"},
    ).json()
    res_l1 = client.post(
        f"/disputes/{d2['id']}/resolve",
        headers=l1_headers,
        json={"outcome": "CONTINUE_COLLECTION", "note": "Verified with branch; resume polite follow-up"},
    )
    assert res_l1.status_code == 200
    assert res_l1.json()["case_status"] == CaseStatus.IN_PROGRESS.value
    assert res_l1.json()["case_status"] not in (CaseStatus.PAID.value, CaseStatus.CLOSED.value)

    # Timeline includes DISPUTE events.
    tl = client.get(f"/cases/{ramesh_id}/timeline", headers=agent1_headers).json()["items"]
    assert any(item["event_type"] == "DISPUTE" and "raised" in item["title"].lower() for item in tl)
    assert any(item["event_type"] == "DISPUTE" and "resolved" in item["title"].lower() for item in tl)

    actions = _assert_clean_audit_chain(
        db_session_factory,
        [
            "Ramesh Patil",
            "9876543210",
            "DEMO-ACC-0001",
            "late fee was waived in branch email",
            "Temporary medical expense",
        ],
    )
    assert {"DISPUTE_RAISED", "DISPUTE_RESOLVED", "NUDGE_BLOCKED"}.issubset(actions)


def test_open_promise_nudge_blocks_early_and_sends_day_before_respecting_guards(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Open promise pauses nudges before due date, sends day-before reminder respecting quiet hours & cap."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")
    today = _ist_today()
    promised_date = today + timedelta(days=4)

    p_resp = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={"promised_date": promised_date.isoformat(), "promised_amount": "20000.00"},
    )
    assert p_resp.status_code == 200

    # 2 days before promised date -> SKIPPED.
    early_at = datetime.combine(promised_date - timedelta(days=2), time(10, 0), tzinfo=IST)
    early_nudge = client.post(
        f"/cases/{ramesh_id}/nudges",
        headers=l2_headers,
        json={"at": early_at.isoformat()},
    )
    assert early_nudge.status_code == 200
    assert early_nudge.json()["status"] == "SKIPPED"
    assert "promise" in early_nudge.json()["reason"].lower()

    # Day before promised date at 9 PM IST -> blocked by quiet hours!
    day_before_night = datetime.combine(promised_date - timedelta(days=1), time(21, 0), tzinfo=IST)
    night_nudge = client.post(
        f"/cases/{ramesh_id}/nudges",
        headers=l2_headers,
        json={"at": day_before_night.isoformat()},
    )
    assert night_nudge.status_code == 200
    assert night_nudge.json()["status"] == ContactStatus.BLOCKED_QUIET_HOURS.value

    # Day before promised date at 10 AM IST -> reminder nudge SENT with payment link & fair tone.
    day_before_morning = datetime.combine(promised_date - timedelta(days=1), time(10, 0), tzinfo=IST)
    reminder = client.post(
        f"/cases/{ramesh_id}/nudges",
        headers=l2_headers,
        json={"at": day_before_morning.isoformat()},
    )
    assert reminder.status_code == 200
    assert reminder.json()["status"] == ContactStatus.SENT.value
    assert reminder.json()["payment_link"]["token"]

    with db_session_factory() as session:
        sent_attempt = (
            session.query(ContactAttempt)
            .filter_by(case_id=ramesh_id, status=ContactStatus.SENT)
            .one()
        )
        assert promised_date.isoformat() in (sent_attempt.message or "")
        assert "20,000.00" in (sent_attempt.message or "")

        # Seed 2 more SENT attempts inside the last 7 days to hit the weekly cap of 3.
        for offset in (1, 2):
            session.add(
                ContactAttempt(
                    case_id=ramesh_id,
                    channel=ContactChannel.SMS,
                    status=ContactStatus.SENT,
                    message="Prior test nudge",
                    sent_at=day_before_morning.astimezone(timezone.utc) - timedelta(hours=offset),
                )
            )
        session.commit()

    capped = client.post(
        f"/cases/{ramesh_id}/nudges",
        headers=l2_headers,
        json={"at": (day_before_morning + timedelta(minutes=30)).isoformat()},
    )
    assert capped.status_code == 200
    assert capped.json()["status"] == ContactStatus.BLOCKED_FREQUENCY_CAP.value


def test_role_scoping_filters_and_production_at_override_guard(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /promises and GET /escalations enforce role scope & filters; production blocks `at`."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")

    # Add an isolated team under l1manager with its own L2 manager & agent.
    with db_session_factory() as session:
        l1 = session.query(User).filter_by(username="l1manager").one()
        peer_l2 = User(
            username="l2other",
            password_hash=hash_password("Test@123", iterations=1000),
            full_name="Other L2",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
            pin_codes=["440001"],
            is_active=True,
        )
        session.add(peer_l2)
        session.commit()
    peer_l2_headers = _headers_for(db_session_factory, test_settings, "l2other")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")  # agent1
    priya_id = _case_id(db_session_factory, "DEMO-ACC-0004")  # agent2
    today = _ist_today()

    client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={"promised_date": (today + timedelta(days=1)).isoformat(), "promised_amount": "5000"},
    )
    client.post(
        f"/cases/{priya_id}/promises",
        headers=agent2_headers,
        json={"promised_date": (today + timedelta(days=6)).isoformat(), "promised_amount": "4000"},
    )

    # Agent sees only own promise; L2 sees team (2); unrelated peer L2 sees 0; EXEC sees 2.
    assert client.get("/promises", headers=agent1_headers).json()["total"] == 1
    assert client.get("/promises", headers=agent2_headers).json()["total"] == 1
    assert client.get("/promises", headers=l2_headers).json()["total"] == 2
    assert client.get("/promises", headers=peer_l2_headers).json()["total"] == 0
    assert client.get("/promises", headers=exec_headers).json()["total"] == 2

    # Filters: due_before, status, case_id, pagination.
    due_filtered = client.get(
        f"/promises?status=OPEN&due_before={(today + timedelta(days=2)).isoformat()}&page=1&page_size=10",
        headers=exec_headers,
    )
    assert due_filtered.status_code == 200
    assert due_filtered.json()["total"] == 1
    assert due_filtered.json()["items"][0]["case_id"] == ramesh_id

    # Escalate Ramesh -> peer L2 sees 0 escalations, l2manager sees 1.
    after_grace = datetime.combine(today + timedelta(days=4), time(1, 0), tzinfo=IST)
    client.post("/promises/check", headers=l2_headers, json={"at": after_grace.isoformat()})
    assert client.get("/escalations", headers=l2_headers).json()["total"] == 1
    assert client.get("/escalations", headers=peer_l2_headers).json()["total"] == 0

    # Production environment rejects `at` override on POST /promises/check.
    prod_settings = Settings(
        _env_file=None,
        environment="production",
        secret_key=TEST_SECRET,
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
    )
    monkeypatch.setattr(app_main, "init_db", lambda: None)
    app_main.app.dependency_overrides[get_settings] = lambda: prod_settings
    resp = client.post(
        "/promises/check",
        headers=exec_headers,
        json={"at": after_grace.isoformat()},
    )
    assert resp.status_code == 403


@pytest.mark.skipif(is_postgres_test_env(), reason="Legacy SQLite ALTER TABLE upgrade test")
def test_init_db_upgrades_pre_module7_sqlite_tables_idempotently(tmp_path: Path) -> None:
    """init_db() adds all Module 7 columns idempotently to an older SQLite database."""
    db_path = tmp_path / "legacy.db"
    engine = create_engine_for_url(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(80) UNIQUE NOT NULL)"))
        conn.execute(text("CREATE TABLE borrowers (id INTEGER PRIMARY KEY, pin_code VARCHAR(16) NOT NULL)"))
        conn.execute(
            text(
                "CREATE TABLE loan_accounts (id INTEGER PRIMARY KEY, account_number VARCHAR(64) UNIQUE NOT NULL, "
                "borrower_id INTEGER NOT NULL, loan_amount NUMERIC(14,2) NOT NULL, emi_amount NUMERIC(14,2) NOT NULL, "
                "overdue_amount NUMERIC(14,2) NOT NULL, missed_emis INTEGER NOT NULL, dpd INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE cases (id INTEGER PRIMARY KEY, account_id INTEGER UNIQUE NOT NULL, "
                "status VARCHAR(12) NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE promises (id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, "
                "promised_date DATE NOT NULL, promised_amount NUMERIC(14,2) NOT NULL, "
                "status VARCHAR(6) NOT NULL, escalated_to INTEGER, created_by INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE disputes (id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, "
                "reason TEXT NOT NULL, status VARCHAR(9) NOT NULL, owner_id INTEGER)"
            )
        )

    init_db(engine)
    init_db(engine)  # Must succeed a second time idempotently.

    with engine.connect() as conn:
        assert "broken_promises" in {r[1] for r in conn.execute(text("PRAGMA table_info(loan_accounts)"))}
        case_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(cases)"))}
        assert {"next_action", "next_action_note"}.issubset(case_cols)
        promise_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(promises)"))}
        assert {"note", "cancel_reason", "created_at", "resolved_at"}.issubset(promise_cols)
        dispute_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(disputes)"))}
        assert {"reason_code", "resolution_outcome", "resolution_note", "created_by", "resolved_by", "created_at", "resolved_at"}.issubset(dispute_cols)
    engine.dispose()
