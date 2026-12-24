"""Tests for Module R suggested visit route planning (straight-line haversine distance)."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, time, timedelta, timezone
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
from app.core.database import get_db, init_db, utc_now  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.engagement import Promise  # noqa: E402
from app.models.enums import CaseChannel, CaseStatus, PromiseStatus, UserRole  # noqa: E402
from app.models.governance import AuditLog, ConfigSetting  # noqa: E402
from app.models.tracking import AgentLocation, AgentShift  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.routing_plan import (  # noqa: E402
    build_agent_route_plan,
    haversine_km,
    order_stops_priority_nn_2opt,
)
from tests.db_helper import create_test_engine  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
TEST_SECRET = "test-secret-key-for-recoveriq-module-r-routes"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-module-r"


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
    engine = create_test_engine(tmp_path / "test_routing_plan.db")
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as session:
        exec_user = User(
            username="exec",
            password_hash=hash_password("Pass123!"),
            full_name="Executive Demo",
            role=UserRole.EXECUTIVE,
        )
        l1 = User(
            username="l1",
            password_hash=hash_password("Pass123!"),
            full_name="L1 Manager",
            role=UserRole.L1_MANAGER,
        )
        session.add_all([exec_user, l1])
        session.flush()
        l2_a = User(
            username="l2_a",
            password_hash=hash_password("Pass123!"),
            full_name="L2 Team A",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
        )
        l2_b = User(
            username="l2_b",
            password_hash=hash_password("Pass123!"),
            full_name="L2 Team B",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
        )
        session.add_all([l2_a, l2_b])
        session.flush()
        agent1 = User(
            username="agent1",
            password_hash=hash_password("Pass123!"),
            full_name="Agent One",
            role=UserRole.AGENT,
            manager_id=l2_a.id,
            pin_codes=["411030", "411001", "400001"],
        )
        agent2 = User(
            username="agent2",
            password_hash=hash_password("Pass123!"),
            full_name="Agent Two",
            role=UserRole.AGENT,
            manager_id=l2_b.id,
            pin_codes=["560001"],
        )
        session.add_all([agent1, agent2])
        session.commit()
    try:
        yield SessionLocal
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_session_factory, test_settings: Settings):
    def _override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app_main.app.dependency_overrides[get_db] = _override_get_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        yield TestClient(app_main.app)
    finally:
        app_main.app.dependency_overrides.clear()


def _headers_for(db_session_factory, test_settings: Settings, username: str) -> dict[str, str]:
    with db_session_factory() as session:
        user = session.query(User).filter_by(username=username).one()
        token = create_access_token(user_id=user.id, role=user.role, settings=test_settings)
    return {"Authorization": f"Bearer {token}"}


def _seed_case(
    session,
    *,
    account_number: str,
    full_name: str,
    phone: str,
    city: str,
    pin_code: str,
    agent_id: int,
    score: int,
    channel: CaseChannel = CaseChannel.FIELD,
    status: CaseStatus = CaseStatus.ASSIGNED,
    dpd: int = 45,
    overdue: str = "15000.00",
) -> Case:
    borrower = Borrower(
        full_name=full_name,
        phone=phone,
        email=f"{account_number.lower()}@demo.invalid",
        address="12 Private Street Name",
        city=city,
        state="Maharashtra",
        pin_code=pin_code,
        preferred_language="en",
    )
    session.add(borrower)
    session.flush()
    account = LoanAccount(
        account_number=account_number,
        borrower_id=borrower.id,
        loan_amount=Decimal("100000.00"),
        emi_amount=Decimal("5000.00"),
        overdue_amount=Decimal(overdue),
        missed_emis=2,
        dpd=dpd,
        broken_promises=0,
    )
    session.add(account)
    session.flush()
    case = Case(
        account_id=account.id,
        status=status,
        channel=channel,
        assigned_agent_id=agent_id,
        risk_score=score,
        is_default=False,
    )
    session.add(case)
    session.flush()
    return case


def test_haversine_known_values() -> None:
    assert haversine_km(18.5105, 73.8446, 18.5105, 73.8446) == 0.0
    # One degree of longitude along the equator is ~111.195 km on mean Earth sphere.
    eq_deg = haversine_km(0.0, 0.0, 0.0, 1.0)
    assert 111.1 < eq_deg < 111.3
    # One degree of latitude is ~111.195 km.
    lat_deg = haversine_km(18.0, 73.0, 19.0, 73.0)
    assert 111.1 < lat_deg < 111.3
    # Mumbai 400001 -> Pune 411030 straight-line distance is ~116.5 km.
    mum_pune = haversine_km(18.9388, 72.8354, 18.5105, 73.8446)
    assert 115.0 < mum_pune < 118.5


def test_known_small_ordering_and_determinism() -> None:
    # Line along latitude 0: start at (0, 0). Stops at lon 0.3 (A), 0.1 (B), 0.2 (C), all score 80.
    # Pure distance ordering must visit B -> C -> A (total ~33.36 km, vs worklist A -> B -> C ~77.84 km).
    stops = [
        {"case_id": 1, "lat": 0.0, "lng": 0.3, "risk_score": 80, "dpd": 50, "overdue_amount": Decimal("10000")},
        {"case_id": 2, "lat": 0.0, "lng": 0.1, "risk_score": 80, "dpd": 50, "overdue_amount": Decimal("10000")},
        {"case_id": 3, "lat": 0.0, "lng": 0.2, "risk_score": 80, "dpd": 50, "overdue_amount": Decimal("10000")},
    ]
    ordered_1, capped_1 = order_stops_priority_nn_2opt(
        stops, (0.0, 0.0), risk_weight=0.0, distance_weight=1.0
    )
    ordered_2, capped_2 = order_stops_priority_nn_2opt(
        stops, (0.0, 0.0), risk_weight=0.0, distance_weight=1.0
    )
    assert [s["case_id"] for s in ordered_1] == [2, 3, 1]
    assert [s["case_id"] for s in ordered_2] == [2, 3, 1]
    assert not capped_1 and not capped_2

    # Pure risk priority (distance_weight=0) preserves descending score order even if farther first.
    risk_stops = [
        {"case_id": 10, "lat": 0.0, "lng": 0.8, "risk_score": 95, "dpd": 90, "overdue_amount": Decimal("40000")},
        {"case_id": 11, "lat": 0.0, "lng": 0.05, "risk_score": 55, "dpd": 30, "overdue_amount": Decimal("10000")},
        {"case_id": 12, "lat": 0.0, "lng": 0.4, "risk_score": 75, "dpd": 60, "overdue_amount": Decimal("20000")},
    ]
    ordered_risk, _ = order_stops_priority_nn_2opt(
        risk_stops, (0.0, 0.0), risk_weight=5.0, distance_weight=0.0
    )
    assert [s["case_id"] for s in ordered_risk] == [10, 12, 11]

    # 2-opt uncrossing check: crossing rectangle starts at (0,0), NN may zig-zag when weighted,
    # pure distance ordering must produce a shorter perimeter than diagonal crossing order.
    rect_stops = [
        {"case_id": 20, "lat": 0.0, "lng": 0.0, "risk_score": 80, "dpd": 50, "overdue_amount": Decimal("10000")},
        {"case_id": 21, "lat": 0.1, "lng": 0.1, "risk_score": 80, "dpd": 50, "overdue_amount": Decimal("10000")},
        {"case_id": 22, "lat": 0.0, "lng": 0.1, "risk_score": 80, "dpd": 50, "overdue_amount": Decimal("10000")},
        {"case_id": 23, "lat": 0.1, "lng": 0.0, "risk_score": 80, "dpd": 50, "overdue_amount": Decimal("10000")},
    ]
    ordered_rect, _ = order_stops_priority_nn_2opt(
        rect_stops, (0.0, -0.05), risk_weight=0.0, distance_weight=1.0
    )
    assert ordered_rect[0]["case_id"] == 20
    # Must follow edges around the square rather than jumping across the diagonal first.
    assert ordered_rect[1]["case_id"] in (22, 23)
    assert ordered_rect[2]["case_id"] == 21


def test_exclusions_unknown_pins_start_point_window_cap_and_totals(db_session_factory) -> None:
    daytime_utc = datetime.combine(date(2026, 12, 22), time(11, 0), tzinfo=IST).astimezone(timezone.utc)
    night_utc = datetime.combine(date(2026, 12, 22), time(21, 30), tzinfo=IST).astimezone(timezone.utc)
    local_today = daytime_utc.astimezone(IST).date()

    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        agent2 = session.query(User).filter_by(username="agent2").one()

        # Included open FIELD cases (intentionally ordered far-first in worklist score order).
        c_mum = _seed_case(
            session,
            account_number="RT-MUM-1",
            full_name="Asha Mehta",
            phone="9811111101",
            city="Mumbai",
            pin_code="400001",
            agent_id=agent1.id,
            score=90,
        )
        c_pune_camp = _seed_case(
            session,
            account_number="RT-PNQ-2",
            full_name="Bala Rao",
            phone="9811111102",
            city="Pune",
            pin_code="411001",
            agent_id=agent1.id,
            score=85,
        )
        c_pune_peth = _seed_case(
            session,
            account_number="RT-PNQ-3",
            full_name="Chitra Joshi",
            phone="9811111103",
            city="Pune",
            pin_code="411030",
            agent_id=agent1.id,
            score=80,
        )
        # Included: promise due TODAY (not future).
        c_due_today = _seed_case(
            session,
            account_number="RT-DUE-TODAY",
            full_name="Deepak Kulkarni",
            phone="9811111104",
            city="Nashik",
            pin_code="422001",
            agent_id=agent1.id,
            score=78,
            status=CaseStatus.PROMISE_MADE,
        )
        session.add(
            Promise(
                case_id=c_due_today.id,
                promised_date=local_today,
                promised_amount=Decimal("5000.00"),
                status=PromiseStatus.OPEN,
                created_by=agent1.id,
            )
        )

        # Excluded cases: PAID, CLOSED, DISPUTED, DIGITAL, future OPEN promise, other agent's case.
        _seed_case(
            session, account_number="RT-PAID", full_name="Paid User", phone="9811111105",
            city="Pune", pin_code="411030", agent_id=agent1.id, score=95, status=CaseStatus.PAID,
        )
        _seed_case(
            session, account_number="RT-CLOSED", full_name="Closed User", phone="9811111106",
            city="Pune", pin_code="411030", agent_id=agent1.id, score=95, status=CaseStatus.CLOSED,
        )
        _seed_case(
            session, account_number="RT-DISPUTED", full_name="Disp User", phone="9811111107",
            city="Pune", pin_code="411030", agent_id=agent1.id, score=95, status=CaseStatus.DISPUTED,
        )
        _seed_case(
            session, account_number="RT-DIGITAL", full_name="Dig User", phone="9811111108",
            city="Pune", pin_code="411030", agent_id=agent1.id, score=95, channel=CaseChannel.DIGITAL,
        )
        c_future = _seed_case(
            session, account_number="RT-FUTURE-P", full_name="Future Promise", phone="9811111109",
            city="Pune", pin_code="411030", agent_id=agent1.id, score=95, status=CaseStatus.PROMISE_MADE,
        )
        session.add(
            Promise(
                case_id=c_future.id,
                promised_date=local_today + timedelta(days=3),
                promised_amount=Decimal("5000.00"),
                status=PromiseStatus.OPEN,
                created_by=agent1.id,
            )
        )
        _seed_case(
            session, account_number="RT-OTHER-AGENT", full_name="Other Agent", phone="9811111110",
            city="Bengaluru", pin_code="560001", agent_id=agent2.id, score=99,
        )

        # Missing pin code -> must appear in location_unknown.
        c_unknown = _seed_case(
            session, account_number="RT-UNKNOWN", full_name="Unknown Pin", phone="9811111111",
            city="Smalltown", pin_code="999999", agent_id=agent1.id, score=88,
        )

        # Set pure distance weight so route puts Pune stops before Mumbai/Nashik.
        session.query(ConfigSetting).filter_by(key="route_risk_weight").update({"value": "0.0"})
        session.query(ConfigSetting).filter_by(key="route_distance_weight").update({"value": "1.0"})
        session.commit()

        # No active shift -> fallback to first assigned pin code (411030).
        plan = build_agent_route_plan(session, agent=agent1, now=daytime_utc)
        assert plan["start_point"]["source"] == "ASSIGNED_PIN_CODE"
        assert plan["start_point"]["pin_code"] == "411030"
        assert plan["outside_visit_window"] is False
        assert plan["visit_window_warning"] is None

        stop_ids = [s["case_id"] for s in plan["stops"]]
        assert set(stop_ids) == {c_mum.id, c_pune_camp.id, c_pune_peth.id, c_due_today.id}
        assert stop_ids[0] == c_pune_peth.id  # 0 km from assigned pin 411030
        assert stop_ids[1] == c_pune_camp.id  # ~3.9 km next
        assert [u["case_id"] for u in plan["location_unknown"]] == [c_unknown.id]
        assert plan["totals"]["excluded_disputed"] == 1
        assert plan["totals"]["excluded_future_promises"] == 1
        assert plan["totals"]["unknown_count"] == 1
        assert plan["totals"]["stop_count"] == 4

        # Totals match displayed legs exactly.
        sum_legs = round(sum(s["distance_from_prev_km"] for s in plan["stops"]), 2)
        assert plan["totals"]["suggested_total_km"] == sum_legs
        assert plan["stops"][-1]["cumulative_km"] == sum_legs
        assert plan["totals"]["difference_km"] == round(
            plan["totals"]["suggested_total_km"] - plan["totals"]["current_order_total_km"], 2
        )
        assert plan["totals"]["suggested_total_km"] <= plan["totals"]["current_order_total_km"]
        # First name only (no surnames) and straight-line disclaimer present.
        assert plan["stops"][0]["first_name"] == "Chitra"
        assert "Chitra Joshi" not in json.dumps(plan, default=str)
        assert "straight-line" in plan["disclaimer"].lower()

        # Determinism check.
        plan_2 = build_agent_route_plan(session, agent=agent1, now=daytime_utc)
        assert plan_2["stops"] == plan["stops"]
        assert plan_2["totals"] == plan["totals"]

        # Fresh active-shift ping overrides assigned pin code start point.
        shift = AgentShift(agent_id=agent1.id, started_at=daytime_utc - timedelta(minutes=20))
        session.add(shift)
        session.flush()
        session.add(
            AgentLocation(
                agent_id=agent1.id,
                shift_id=shift.id,
                latitude=18.9390,
                longitude=72.8350,
                accuracy_m=10.0,
                recorded_at=daytime_utc - timedelta(minutes=2),
            )
        )
        session.commit()
        ping_plan = build_agent_route_plan(session, agent=agent1, now=daytime_utc)
        assert ping_plan["start_point"]["source"] == "ACTIVE_SHIFT_PING"
        assert ping_plan["stops"][0]["case_id"] == c_mum.id

        # Stale ping (> 10 min) falls back to assigned pin code.
        session.query(AgentLocation).update({"recorded_at": daytime_utc - timedelta(minutes=25)})
        session.commit()
        stale_plan = build_agent_route_plan(session, agent=agent1, now=daytime_utc)
        assert stale_plan["start_point"]["source"] == "ASSIGNED_PIN_CODE"

        # Outside visit window sets warning but still returns the plan.
        night_plan = build_agent_route_plan(session, agent=agent1, now=night_utc)
        assert night_plan["outside_visit_window"] is True
        assert night_plan["visit_window_warning"] is not None
        assert len(night_plan["stops"]) == 4

        # Stop cap truncates lowest-priority mappable stops transparently.
        session.query(ConfigSetting).filter_by(key="route_max_stops").update({"value": "2"})
        session.commit()
        capped_plan = build_agent_route_plan(session, agent=agent1, now=daytime_utc)
        assert capped_plan["totals"]["stop_count"] == 2
        assert capped_plan["totals"]["truncated_count"] == 2


def test_route_plan_endpoints_rbac_scope_config_and_audit(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        agent2 = session.query(User).filter_by(username="agent2").one()
        l2_a = session.query(User).filter_by(username="l2_a").one()
        _seed_case(
            session,
            account_number="API-RT-01",
            full_name="Ramesh SecretSurname",
            phone="9876543210",
            city="Pune",
            pin_code="411030",
            agent_id=agent1.id,
            score=85,
        )
        _seed_case(
            session,
            account_number="API-RT-02",
            full_name="Sita OtherTeam",
            phone="9876543211",
            city="Bengaluru",
            pin_code="560001",
            agent_id=agent2.id,
            score=80,
        )
        agent1_id, agent2_id, l2_a_id = agent1.id, agent2.id, l2_a.id
        session.commit()

    a1_hdr = _headers_for(db_session_factory, test_settings, "agent1")
    l2_a_hdr = _headers_for(db_session_factory, test_settings, "l2_a")
    l1_hdr = _headers_for(db_session_factory, test_settings, "l1")
    exec_hdr = _headers_for(db_session_factory, test_settings, "exec")

    # Agent sees only own plan (no PII/phone/email/street/account_number).
    own = client.get("/agent/route-plan", headers=a1_hdr)
    assert own.status_code == 200
    body = own.json()
    assert body["agent_id"] == agent1_id
    assert body["totals"]["stop_count"] == 1
    assert body["stops"][0]["first_name"] == "Ramesh"
    blob = json.dumps(body)
    for forbidden in ("SecretSurname", "9876543210", "Private Street", "API-RT-01", "account_number"):
        assert forbidden not in blob

    # Manager route endpoints enforce RBAC and team scope (404 outside scope or non-agent).
    assert client.get("/agent/route-plan", headers=l2_a_hdr).status_code == 403
    assert client.get(f"/manager/agents/{agent2_id}/route-plan", headers=a1_hdr).status_code == 403
    assert client.get(f"/manager/agents/{agent2_id}/route-plan", headers=l2_a_hdr).status_code == 404
    assert client.get(f"/manager/agents/{l2_a_id}/route-plan", headers=l1_hdr).status_code == 404

    mgr_ok = client.get(f"/manager/agents/{agent1_id}/route-plan", headers=l2_a_hdr)
    assert mgr_ok.status_code == 200
    assert mgr_ok.json()["agent_id"] == agent1_id

    # L1 / EXEC can view and edit route settings with validation; L2 cannot write.
    assert client.put("/config/settings", headers=l2_a_hdr, json={"route_max_stops": 15}).status_code == 403
    assert client.put("/config/settings", headers=l1_hdr, json={"route_max_stops": 0}).status_code == 422
    assert client.put("/config/settings", headers=l1_hdr, json={"route_max_stops": 101}).status_code == 422
    assert client.put("/config/settings", headers=l1_hdr, json={"route_risk_weight": -1}).status_code == 422
    assert client.put("/config/settings", headers=l1_hdr, json={"route_distance_weight": 11}).status_code == 422
    upd = client.put(
        "/config/settings",
        headers=exec_hdr,
        json={"route_max_stops": 15, "route_risk_weight": 2.5, "route_distance_weight": 0.5},
    )
    assert upd.status_code == 200
    assert upd.json()["route_max_stops"] == 15
    assert upd.json()["route_risk_weight"] == "2.50"
    assert upd.json()["route_distance_weight"] == "0.50"

    # Audit log records ROUTE_PLAN_VIEWED with IDs and counts only — zero coordinates or PII.
    with db_session_factory() as session:
        ok, broken_id = verify_audit_chain(session)
        assert ok is True and broken_id is None
        row = (
            session.query(AuditLog)
            .filter(AuditLog.action == "ROUTE_PLAN_VIEWED")
            .order_by(AuditLog.id.desc())
            .first()
        )
        assert row is not None
        details_blob = json.dumps(row.details or {})
        assert row.details["agent_id"] == agent1_id
        for forbidden in ("lat", "lng", "latitude", "longitude", "Ramesh", "9876543210", "API-RT-01"):
            assert forbidden not in details_blob
