"""Tests for Module 9B manager score overrides, limits, expiry, revoke, ordering, routing, and audits."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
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
from app.core.database import get_db, init_db, utc_now  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case, CaseScoreOverride, RiskScore, mark_case_paid_or_closed  # noqa: E402
from app.models.engagement import Payment  # noqa: E402
from app.models.enums import CaseChannel, CaseStatus, PaymentMode, PaymentStatus, UserRole  # noqa: E402
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.learning import cleanup_expired_learning_records  # noqa: E402
from app.services.overrides import expire_stale_score_overrides  # noqa: E402

TEST_SECRET = "test-secret-key-for-recoveriq-module9b-overrides"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(_env_file=None, secret_key=TEST_SECRET, environment="test")


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_overrides.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    fast_hash = hash_password("Test@123", iterations=1000)

    with factory() as session:
        exec_u = User(username="exec", password_hash=fast_hash, full_name="Exec User", role=UserRole.EXECUTIVE)
        session.add(exec_u)
        session.flush()
        l1 = User(username="l1", password_hash=fast_hash, full_name="L1 User", role=UserRole.L1_MANAGER, manager_id=exec_u.id)
        session.add(l1)
        session.flush()
        l2_a = User(username="l2a", password_hash=fast_hash, full_name="L2 Team A", role=UserRole.L2_MANAGER, manager_id=l1.id)
        l2_b = User(username="l2b", password_hash=fast_hash, full_name="L2 Team B", role=UserRole.L2_MANAGER, manager_id=l1.id)
        session.add_all([l2_a, l2_b])
        session.flush()
        a1 = User(username="agent1", password_hash=fast_hash, full_name="Agent One", role=UserRole.AGENT, manager_id=l2_a.id, pin_codes=["411030"])
        a2 = User(username="agent2", password_hash=fast_hash, full_name="Agent Two", role=UserRole.AGENT, manager_id=l2_b.id, pin_codes=["422001"])
        session.add_all([a1, a2])
        session.flush()

        def _make_case(idx: int, score: int, agent: User | None, status: CaseStatus = CaseStatus.ASSIGNED, channel: CaseChannel | None = CaseChannel.FIELD) -> Case:
            b = Borrower(
                full_name=f"Borrower Ov {idx}",
                phone=f"982200{idx:04d}",
                email=f"ov{idx}@demo.invalid",
                address=f"{idx} Private Road",
                city="Pune",
                state="Maharashtra",
                pin_code="411030",
                preferred_language="mr",
            )
            session.add(b)
            session.flush()
            acc = LoanAccount(
                account_number=f"OV-ACC-{idx:04d}",
                borrower_id=b.id,
                loan_amount=Decimal("100000"),
                emi_amount=Decimal("5000"),
                overdue_amount=Decimal("20000"),
                missed_emis=2,
                dpd=40,
                last_payment_date=date.today() - timedelta(days=40),
            )
            session.add(acc)
            session.flush()
            c = Case(
                account_id=acc.id,
                status=status,
                channel=channel,
                risk_score=score,
                is_default=False,
                assigned_agent_id=agent.id if agent else None,
            )
            session.add(c)
            session.flush()
            session.add(RiskScore(case_id=c.id, score=score, reasons=[f"Computed {score}"], model_version="rules-v1"))
            return c

        c_low = _make_case(1, 30, a1)
        c_high = _make_case(2, 80, a1)
        c_team_b = _make_case(3, 50, a2)
        c_unrouted = _make_case(4, 30, None, status=CaseStatus.NEW, channel=None)
        c_paid = _make_case(5, 65, a1)
        pay = Payment(
            case_id=c_paid.id,
            amount=Decimal("20000"),
            mode=PaymentMode.LINK,
            idempotency_key="ov-paid-1",
            gateway_reference="GW-OV-1",
            status=PaymentStatus.CONFIRMED,
            confirmed_at=utc_now(),
        )
        session.add(pay)
        session.flush()
        mark_case_paid_or_closed(session, c_paid, CaseStatus.PAID, payment_id=pay.id)
        session.commit()

        ids = {
            "low": c_low.id,
            "high": c_high.id,
            "team_b": c_team_b.id,
            "unrouted": c_unrouted.id,
            "paid": c_paid.id,
        }

    yield factory, ids
    engine.dispose()


@pytest.fixture()
def client(db_session_factory, test_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    factory, _ids = db_session_factory
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    def _override_db():
        with factory() as session:
            yield session

    app_main.app.dependency_overrides[get_db] = _override_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app_main.app) as c:
        yield c
    app_main.app.dependency_overrides.clear()


def _headers(factory, settings: Settings, username: str) -> dict[str, str]:
    with factory() as session:
        user = session.query(User).filter_by(username=username).one()
        tok = create_access_token(user_id=user.id, role=user.role, settings=settings)
    return {"Authorization": f"Bearer {tok}"}


def test_score_override_role_limits_validation_and_closed_guard(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    factory, ids = db_session_factory
    agent_h = _headers(factory, test_settings, "agent1")
    l2a_h = _headers(factory, test_settings, "l2a")
    l1_h = _headers(factory, test_settings, "l1")
    exec_h = _headers(factory, test_settings, "exec")

    # Agents get 403.
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=agent_h,
        json={"new_score": 45, "reason": "Agent attempting override"},
    ).status_code == 403
    assert client.post(
        f"/cases/{ids['low']}/score-override/revoke",
        headers=agent_h,
    ).status_code == 403

    # Out-of-team L2 gets 403.
    assert client.post(
        f"/cases/{ids['team_b']}/score-override",
        headers=l2a_h,
        json={"new_score": 60, "reason": "Cross team override attempt"},
    ).status_code == 403

    # L2 delta > 30 gets 403; delta == 30 succeeds.
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l2a_h,
        json={"new_score": 61, "reason": "Trying 31 point increase"},
    ).status_code == 403
    ok_l2 = client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l2a_h,
        json={"new_score": 60, "reason": "Exact 30 point bump after call 9876543210", "expires_in_days": 5},
    )
    assert ok_l2.status_code == 200
    assert ok_l2.json()["override_score"] == 60
    assert ok_l2.json()["original_score"] == 30
    assert "9876543210" not in ok_l2.json()["reason"]

    # Validation checks: both/neither, short reason, whitespace reason, expires bounds, extra keys.
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l1_h,
        json={"new_band": "HIGH", "new_score": 90, "reason": "Both fields supplied"},
    ).status_code == 400
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l1_h,
        json={"reason": "Neither score nor band provided"},
    ).status_code == 400
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l1_h,
        json={"new_score": 90, "reason": "Too short"},
    ).status_code == 422
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l1_h,
        json={"new_score": 90, "reason": "            "},
    ).status_code == 400
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l1_h,
        json={"new_score": 90, "reason": "Invalid expiry days", "expires_in_days": 31},
    ).status_code == 422
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l1_h,
        json={"new_score": 105, "reason": "Invalid out of range score"},
    ).status_code == 422
    assert client.post(
        f"/cases/{ids['low']}/score-override",
        headers=l1_h,
        json={"new_score": 50, "reason": "Valid reason with extra field", "risk_score": 99},
    ).status_code == 422

    # PAID case cannot be overridden or revoked (409).
    assert client.post(
        f"/cases/{ids['paid']}/score-override",
        headers=exec_h,
        json={"new_score": 10, "reason": "Attempt on settled case"},
    ).status_code == 409
    assert client.post(
        f"/cases/{ids['paid']}/score-override/revoke",
        headers=exec_h,
    ).status_code == 409

    # L1 / EXEC can override full range (e.g. 30 -> 95).
    ok_exec = client.post(
        f"/cases/{ids['low']}/score-override",
        headers=exec_h,
        json={"new_score": 95, "reason": "Executive review confirmed high urgency"},
    )
    assert ok_exec.status_code == 200
    assert ok_exec.json()["override_score"] == 95
    assert ok_exec.json()["override_band"] == "HIGH"


def test_override_preserves_history_drives_ordering_routing_revoke_and_expiry(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    factory, ids = db_session_factory
    exec_h = _headers(factory, test_settings, "exec")
    agent_h = _headers(factory, test_settings, "agent1")

    # Override c_low (30) -> 95 so it jumps ahead of c_high (80).
    secret_reason = "Manual escalation note with private text marker"
    set_resp = client.post(
        f"/cases/{ids['low']}/score-override",
        headers=exec_h,
        json={"new_score": 95, "reason": secret_reason, "expires_in_days": 7},
    )
    assert set_resp.status_code == 200

    # Original computed risk_score and risk_scores history remain completely untouched.
    with factory() as session:
        c_low = session.get(Case, ids["low"])
        assert c_low is not None and c_low.risk_score == 30
        history = session.query(RiskScore).filter_by(case_id=ids["low"]).all()
        assert len(history) == 1 and history[0].score == 30

    # GET /cases orders by effective score (95 before 80) and filters by overridden band.
    listed = client.get("/cases?sort_by=risk_score&sort_dir=desc", headers=exec_h).json()["items"]
    assert listed[0]["id"] == ids["low"]
    assert listed[0]["risk_score"] == 95
    assert listed[0]["original_risk_score"] == 30
    assert listed[0]["active_override"]["override_score"] == 95
    high_only = client.get("/cases?risk_band=HIGH", headers=exec_h).json()["items"]
    assert ids["low"] in [item["id"] for item in high_only]

    # Agent sees the override badge on GET /cases/{id}.
    detail_agent = client.get(f"/cases/{ids['low']}", headers=agent_h).json()
    assert detail_agent["risk_score"] == 95
    assert detail_agent["original_risk_score"] == 30
    assert detail_agent["active_override"]["override_score"] == 95

    # Routing uses active override: c_unrouted (computed 30) overridden to HIGH (75) routes to FIELD.
    assert client.post(
        f"/cases/{ids['unrouted']}/score-override",
        headers=exec_h,
        json={"new_band": "HIGH", "reason": "Confirmed field follow-up needed"},
    ).status_code == 200
    alloc = client.post("/allocation/run", headers=exec_h)
    assert alloc.status_code == 200
    assert alloc.json()["routed_field"] >= 1
    with factory() as session:
        routed_case = session.get(Case, ids["unrouted"])
        assert routed_case is not None and routed_case.channel == CaseChannel.FIELD
        assert routed_case.risk_score == 30  # computed score unchanged!

    # Revoke restores ordering (80 before 30).
    rev = client.post(f"/cases/{ids['low']}/score-override/revoke", headers=exec_h)
    assert rev.status_code == 200
    listed_after_revoke = client.get("/cases?sort_by=risk_score&sort_dir=desc", headers=exec_h).json()["items"]
    assert listed_after_revoke[0]["id"] == ids["high"]
    assert listed_after_revoke[0]["risk_score"] == 80
    assert client.post(f"/cases/{ids['low']}/score-override/revoke", headers=exec_h).status_code == 404

    # Expiry stops override immediately and writes SCORE_OVERRIDE_EXPIRED exactly once.
    with factory() as session:
        ov_row = session.query(CaseScoreOverride).filter_by(case_id=ids["unrouted"]).one()
        ov_row.expires_at = utc_now() - timedelta(minutes=5)
        session.commit()
        assert expire_stale_score_overrides(session) == 1
        assert expire_stale_score_overrides(session) == 0  # idempotent!

        # Retention pruning deletes expired override older than retention_days.
        ov_row.expires_at = utc_now() - timedelta(days=400)
        session.commit()
        pruned = cleanup_expired_learning_records(session, retention_days=365)
        assert pruned["deleted_overrides"] >= 1

        # Audit chain intact and override audits carry IDs and numbers ONLY (no reason text, no PII).
        ok, broken_id = verify_audit_chain(session)
        assert ok is True and broken_id is None
        ov_audits = (
            session.query(AuditLog)
            .filter(AuditLog.action.in_(["SCORE_OVERRIDDEN", "SCORE_OVERRIDE_REVOKED", "SCORE_OVERRIDE_EXPIRED"]))
            .all()
        )
        assert {a.action for a in ov_audits} == {
            "SCORE_OVERRIDDEN",
            "SCORE_OVERRIDE_REVOKED",
            "SCORE_OVERRIDE_EXPIRED",
        }
        for row in ov_audits:
            blob = json.dumps(row.details or {})
            assert "private text marker" not in blob
            assert "Borrower Ov" not in blob
            assert "982200" not in blob
            assert "Private Road" not in blob
            assert "reason" not in (row.details or {})
