"""Tests for Module 8B live shift location tracking, retention, dashboards, and agent progress."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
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
from app.models.engagement import Payment, Visit  # noqa: E402
from app.models.enums import PaymentMode, PaymentStatus, UserRole  # noqa: E402
from app.models.governance import AuditLog  # noqa: E402
from app.models.tracking import AgentLocation, AgentShift  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.location import cleanup_old_locations, list_live_locations  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module8b-only"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="development",
        secret_key=TEST_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
        gateway_webhook_secret="webhook-secret-module8b-1234",
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_path = tmp_path / "test_module8b.db"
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


def _seed_sample_cases(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post(
        "/cases/intake?auto_route=true",
        headers=headers,
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )
    assert resp.status_code == 200


def _assert_audit_clean_no_coords(db_session_factory) -> list[AuditLog]:
    with db_session_factory() as session:
        ok, bad_id = verify_audit_chain(session)
        assert ok is True, f"Audit chain broken at id={bad_id}"
        rows = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        for row in rows:
            blob = json.dumps(row.details or {}).lower()
            assert "latitude" not in blob
            assert "longitude" not in blob
            assert "18.51" not in blob
            assert "73.84" not in blob
        return rows


def test_shifts_ping_rate_limit_stale_trail_scoping_and_retention(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Shift-only pings, 409 without shift, 15s rate limit, LIVE/STALE, scoping, trail 404, retention, audit."""
    agent1_h = _headers_for(db_session_factory, test_settings, "agent1")
    l2_h = _headers_for(db_session_factory, test_settings, "l2manager")
    exec_h = _headers_for(db_session_factory, test_settings, "exec")

    # Add an external L2 + agent outside l2manager's tree.
    with db_session_factory() as session:
        l1 = session.query(User).filter_by(username="l1manager").one()
        other_l2 = User(
            username="l2other",
            password_hash=hash_password("TestPassword@123"),
            full_name="Other L2",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
            pin_codes=["500001"],
            is_active=True,
        )
        session.add(other_l2)
        session.flush()
        other_agent = User(
            username="agent_ext",
            password_hash=hash_password("TestPassword@123"),
            full_name="External Agent",
            role=UserRole.AGENT,
            manager_id=other_l2.id,
            pin_codes=["500001"],
            is_active=True,
        )
        session.add(other_agent)
        session.commit()
        other_agent_id = other_agent.id
        agent1_id = session.query(User).filter_by(username="agent1").one().id

    ext_h = _headers_for(db_session_factory, test_settings, "agent_ext")

    # Agents get 403 on manager location endpoints.
    assert client.get("/manager/live-locations", headers=agent1_h).status_code == 403
    assert client.get(f"/manager/agents/{agent1_id}/trail", headers=agent1_h).status_code == 403

    # Ping without an active shift -> 409.
    no_shift = client.post(
        "/agent/location",
        headers=agent1_h,
        json={"latitude": 18.5105, "longitude": 73.8446, "accuracy_m": 10},
    )
    assert no_shift.status_code == 409

    # Starting shift twice returns the same active shift.
    s1 = client.post("/agent/shift/start", headers=agent1_h)
    s2 = client.post("/agent/shift/start", headers=agent1_h)
    assert s1.status_code == 200 and s2.status_code == 200
    assert s1.json()["id"] == s2.json()["id"]
    assert s1.json()["created"] is True
    assert s2.json()["created"] is False

    # External agent also starts shift and sends ping.
    assert client.post("/agent/shift/start", headers=ext_h).status_code == 200
    assert (
        client.post(
            "/agent/location",
            headers=ext_h,
            json={"latitude": 17.385, "longitude": 78.4867},
        ).status_code
        == 200
    )

    # First ping stores; immediate second ping is rate-limited (200, stored=false).
    p1 = client.post(
        "/agent/location",
        headers=agent1_h,
        json={"latitude": 18.5105, "longitude": 73.8446, "accuracy_m": 9.5},
    )
    assert p1.status_code == 200 and p1.json()["stored"] is True
    p2 = client.post(
        "/agent/location",
        headers=agent1_h,
        json={"latitude": 18.5110, "longitude": 73.8450},
    )
    assert p2.status_code == 200 and p2.json()["stored"] is False

    # Invalid coordinates rejected.
    bad = client.post(
        "/agent/location",
        headers=agent1_h,
        json={"latitude": 99.0, "longitude": 73.8},
    )
    assert bad.status_code == 422

    # Manager live-locations scoping: l2manager sees agent1 only, exec sees both.
    l2_live = client.get("/manager/live-locations", headers=l2_h)
    assert l2_live.status_code == 200
    assert {i["username"] for i in l2_live.json()["items"]} == {"agent1"}
    assert l2_live.json()["items"][0]["state"] == "LIVE"

    exec_live = client.get("/manager/live-locations", headers=exec_h)
    assert {i["username"] for i in exec_live.json()["items"]} == {"agent1", "agent_ext"}

    # Stale detection when checked > 10 minutes after last ping.
    with db_session_factory() as session:
        l2_user = session.query(User).filter_by(username="l2manager").one()
        future_check = datetime.now(timezone.utc) + timedelta(minutes=14)
        stale_res = list_live_locations(session, manager=l2_user, now=future_check)
        assert stale_res["items"][0]["state"] == "STALE"
        assert "min ago" in stale_res["items"][0]["last_seen_label"]

    # Trail scoping: outside-scope agent returns 404; in-scope logs LOCATION_VIEWED without coords.
    assert client.get(f"/manager/agents/{other_agent_id}/trail", headers=l2_h).status_code == 404
    trail = client.get(f"/manager/agents/{agent1_id}/trail", headers=l2_h)
    assert trail.status_code == 200
    assert len(trail.json()["pings"]) == 1

    # End shift stops further pings (409).
    assert client.post("/agent/shift/end", headers=agent1_h).status_code == 200
    after_end = client.post(
        "/agent/location",
        headers=agent1_h,
        json={"latitude": 18.5105, "longitude": 73.8446},
    )
    assert after_end.status_code == 409

    # Retention deletes ONLY rows older than retention_days.
    with db_session_factory() as session:
        shift = session.query(AgentShift).filter_by(agent_id=agent1_id).first()
        old_ping = AgentLocation(
            agent_id=agent1_id,
            shift_id=shift.id,
            latitude=18.5,
            longitude=73.8,
            recorded_at=datetime.now(timezone.utc) - timedelta(days=9),
        )
        session.add(old_ping)
        session.commit()
        before_count = session.query(AgentLocation).count()
        deleted = cleanup_old_locations(session, retention_days=7)
        after_count = session.query(AgentLocation).count()
        assert deleted == 1
        assert after_count == before_count - 1

    rows = _assert_audit_clean_no_coords(db_session_factory)
    actions = {r.action for r in rows}
    assert {"SHIFT_STARTED", "SHIFT_ENDED", "LOCATION_VIEWED", "LOCATIONS_PRUNED"}.issubset(actions)


def test_dashboard_metrics_cost_leaderboard_portfolio_and_agent_progress(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Only CONFIRMED payments count; cost is null at zero; zero-activity agent shows zeros; strict RBAC."""
    agent1_h = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_h = _headers_for(db_session_factory, test_settings, "agent2")
    l2_h = _headers_for(db_session_factory, test_settings, "l2manager")
    l1_h = _headers_for(db_session_factory, test_settings, "l1manager")
    exec_h = _headers_for(db_session_factory, test_settings, "exec")

    # AGENT gets 403 on all /dashboard endpoints.
    for path in (
        "/dashboard/summary",
        "/dashboard/ageing",
        "/dashboard/cost-per-recovery",
        "/dashboard/agents",
        "/dashboard/activity",
        "/dashboard/map-cases",
        "/dashboard/portfolio",
    ):
        assert client.get(path, headers=agent1_h).status_code == 403

    # L2_MANAGER gets 403 on /dashboard/portfolio.
    assert client.get("/dashboard/portfolio", headers=l2_h).status_code == 403

    _seed_sample_cases(client, exec_h)

    # Before any confirmed payment: cost_per_recovery MUST be null with reason.
    cpr_empty = client.get("/dashboard/cost-per-recovery", headers=l2_h)
    assert cpr_empty.status_code == 200
    assert cpr_empty.json()["cost_per_recovery"] is None
    assert cpr_empty.json()["assumptions_label"] == "ILLUSTRATIVE ASSUMPTIONS"
    assert cpr_empty.json()["reason"]

    # Insert an INITIATED payment (must NOT count) and a CONFIRMED payment on Ramesh (MUST count).
    with db_session_factory() as session:
        ramesh_case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0001")
            .one()
        )
        agent1 = session.query(User).filter_by(username="agent1").one()
        ramesh_case.assigned_agent_id = agent1.id
        now = datetime.now(timezone.utc)
        session.add(
            Visit(
                case_id=ramesh_case.id,
                agent_id=agent1.id,
                checkin_time=now,
                latitude=18.51,
                longitude=73.84,
                outcome="Borrower met",
            )
        )
        session.add(
            Payment(
                case_id=ramesh_case.id,
                amount=Decimal("20000.00"),
                mode=PaymentMode.ON_SPOT,
                idempotency_key="idem-init-8b",
                status=PaymentStatus.INITIATED,
            )
        )
        session.add(
            Payment(
                case_id=ramesh_case.id,
                amount=Decimal("10000.00"),
                mode=PaymentMode.ON_SPOT,
                idempotency_key="idem-conf-8b",
                status=PaymentStatus.CONFIRMED,
                confirmed_at=now,
            )
        )
        session.commit()

    # Summary counts ONLY the Rs 10,000 CONFIRMED payment.
    summary = client.get("/dashboard/summary", headers=l2_h).json()
    assert Decimal(summary["confirmed_collected_amount"]) == Decimal("10000.00")
    assert summary["collection_rate"] is not None
    assert summary["total_cases"] == 12

    # Ageing covers all configured buckets.
    ageing = client.get("/dashboard/ageing", headers=l2_h).json()
    assert ageing["total_cases"] == 12
    assert len(ageing["buckets"]) >= 4

    # Cost per recovery uses 1 visit * 250 / 10000 = 0.025 (ROUND_HALF_EVEN -> 0.02).
    cpr = client.get("/dashboard/cost-per-recovery", headers=l2_h).json()
    assert cpr["visits"] == 1
    assert Decimal(cpr["total_cost"]) == Decimal("250.00")
    assert Decimal(cpr["cost_per_recovery"]) == Decimal("0.02")

    # Leaderboard: agent1 leads with Rs 10,000; zero-activity agent2 shows zeros.
    lb = client.get("/dashboard/agents", headers=l2_h).json()
    assert lb["items"][0]["username"] == "agent1"
    assert Decimal(lb["items"][0]["confirmed_collected"]) == Decimal("10000.00")
    by_user = {r["username"]: r for r in lb["items"]}
    assert Decimal(by_user["agent2"]["confirmed_collected"]) == Decimal("0.00")
    assert by_user["agent2"]["visits"] == 0
    assert by_user["agent2"]["calls"] == 0

    # Activity feed exposes first name and masked case ref only (no phone/email/surname).
    act = client.get("/dashboard/activity", headers=l2_h).json()
    blob = json.dumps(act).lower()
    assert "ramesh" in blob
    assert "patil" not in blob
    assert "9876543210" not in blob
    assert "ramesh.patil@demo.invalid" not in blob

    # Map cases resolve approximate pin-code coordinates for all 12 sample rows.
    map_res = client.get("/dashboard/map-cases", headers=l2_h).json()
    assert map_res["total"] == 12
    assert map_res["unmapped_count"] == 0
    assert all(item["is_approximate"] is True for item in map_res["items"])

    # Portfolio accessible to L1 and EXECUTIVE.
    assert client.get("/dashboard/portfolio", headers=l1_h).status_code == 200
    exec_port = client.get("/dashboard/portfolio", headers=exec_h).json()
    assert len(exec_port["by_city"]) >= 4
    assert len(exec_port["by_team"]) >= 1

    # Agent progress: agent1 gets rank #1; idle agent2 gets "No ranking yet" and no other agent's data.
    p1 = client.get("/agent/progress", headers=agent1_h).json()
    assert p1["rank"] == 1
    assert p1["rank_label"] == "#1 of 3"
    assert "agent2" not in json.dumps(p1)

    p2 = client.get("/agent/progress", headers=agent2_h).json()
    assert p2["rank"] is None
    assert p2["rank_label"] == "No ranking yet"
    assert Decimal(p2["confirmed_collected_total"]) == Decimal("0.00")
    assert "agent1" not in json.dumps(p2)
    assert "10000" not in json.dumps(p2)

    _assert_audit_clean_no_coords(db_session_factory)
