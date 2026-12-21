"""Tests for Module 4 channel routing, allocation, reassignment, workload, and config APIs."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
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
from app.models.cases import Allocation, Case  # noqa: E402
from app.models.engagement import Payment  # noqa: E402
from app.models.enums import (  # noqa: E402
    CaseChannel,
    CaseStatus,
    PaymentMode,
    PaymentStatus,
    UserRole,
)
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.routing import get_dpd_bucket  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module4-only"
CSV_HEADER = (
    "account_number,full_name,phone,email,address,city,state,pin_code,preferred_language,"
    "loan_amount,emi_amount,overdue_amount,missed_emis,dpd,last_payment_date,broken_promises\n"
)


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Create an isolated SQLite DB seeded with the 6 demo users."""
    db_path = tmp_path / "test_module4.db"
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


def _upload_csv(
    client: TestClient,
    headers: dict[str, str],
    content: bytes,
    filename: str = "cases.csv",
    auto_route: bool = False,
):
    url = "/cases/intake?auto_route=true" if auto_route else "/cases/intake"
    return client.post(url, headers=headers, files={"file": (filename, content, "text/csv")})


def _case_by_account(session, account_number: str) -> Case:
    return (
        session.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .filter(LoanAccount.account_number == account_number)
        .one()
    )


def test_get_dpd_bucket_boundaries() -> None:
    """DPD bucket helper maps standard boundaries and custom bucket specs accurately."""
    assert get_dpd_bucket(0) == "0"
    assert get_dpd_bucket(1) == "1-30"
    assert get_dpd_bucket(12) == "1-30"
    assert get_dpd_bucket(30) == "1-30"
    assert get_dpd_bucket(31) == "31-60"
    assert get_dpd_bucket(60) == "31-60"
    assert get_dpd_bucket(61) == "61-90"
    assert get_dpd_bucket(90) == "61-90"
    assert get_dpd_bucket(91) == "90+"
    assert get_dpd_bucket(92) == "90+"
    assert get_dpd_bucket(45, "1-15,16-45,46+") == "16-45"
    assert get_dpd_bucket(46, "1-15,16-45,46+") == "46+"


def test_sample_csv_routing_allocation_visibility_and_idempotency(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Ramesh routes FIELD->agent1, Sneha routes DIGITAL unassigned, agent sees own cases, rerun is no-op."""
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")
    agent3_headers = _headers_for(db_session_factory, test_settings, "agent3")

    intake_resp = _upload_csv(client, l2_headers, SAMPLE_CSV_PATH.read_bytes(), "sample_cases.csv")
    assert intake_resp.status_code == 200
    assert intake_resp.json()["created"] == 12
    assert intake_resp.json()["allocation"] is None

    # Agents cannot run allocation or inspect workload/unassigned endpoints.
    assert client.post("/allocation/run", headers=agent1_headers).status_code == 403
    assert client.get("/allocation/workload", headers=agent1_headers).status_code == 403
    assert client.get("/allocation/unassigned", headers=agent1_headers).status_code == 403

    run1 = client.post("/allocation/run", headers=l2_headers)
    assert run1.status_code == 200
    body1 = run1.json()
    assert body1["routed_field"] == 7
    assert body1["routed_digital"] == 5
    assert body1["allocated"] == 7
    assert body1["unassigned"] == []

    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        agent2 = session.query(User).filter_by(username="agent2").one()
        agent3 = session.query(User).filter_by(username="agent3").one()

        ramesh = _case_by_account(session, "DEMO-ACC-0001")
        sneha = _case_by_account(session, "DEMO-ACC-0002")
        vikram = _case_by_account(session, "DEMO-ACC-0005")
        suresh = _case_by_account(session, "DEMO-ACC-0007")
        meera = _case_by_account(session, "DEMO-ACC-0010")

        assert ramesh.risk_score is not None and ramesh.risk_score >= 85
        assert ramesh.channel == CaseChannel.FIELD
        assert ramesh.status == CaseStatus.ASSIGNED
        assert ramesh.assigned_agent_id == agent1.id

        ramesh_alloc = session.query(Allocation).filter_by(case_id=ramesh.id).one()
        assert "411030" in ramesh_alloc.reason
        assert "90+" in ramesh_alloc.reason
        assert "agent1" in ramesh_alloc.reason

        assert sneha.risk_score is not None and 18 <= sneha.risk_score <= 26
        assert sneha.channel == CaseChannel.DIGITAL
        assert sneha.status == CaseStatus.NEW
        assert sneha.assigned_agent_id is None
        assert session.query(Allocation).filter_by(case_id=sneha.id).count() == 0

        # agent3 covers Mumbai and Nagpur FIELD cases.
        assert vikram.assigned_agent_id == agent3.id
        assert suresh.assigned_agent_id == agent3.id
        assert meera.assigned_agent_id == agent3.id
        assert _case_by_account(session, "DEMO-ACC-0004").assigned_agent_id == agent2.id

        ramesh_id = ramesh.id
        vikram_id = vikram.id
        alloc_count_after_run1 = session.query(Allocation).count()
        assert alloc_count_after_run1 == 7

    # Second run is a clean no-op and never re-allocates existing cases.
    run2 = client.post("/allocation/run", headers=l2_headers)
    assert run2.status_code == 200
    assert run2.json() == {
        "routed_field": 0,
        "routed_digital": 0,
        "allocated": 0,
        "unassigned": [],
    }
    with db_session_factory() as session:
        assert session.query(Allocation).count() == 7

    # Agents see only their own assigned cases in GET /cases.
    a1_cases = client.get("/cases", headers=agent1_headers).json()
    a2_cases = client.get("/cases", headers=agent2_headers).json()
    a3_cases = client.get("/cases", headers=agent3_headers).json()
    assert a1_cases["total"] == 2
    assert {item["masked_account"] for item in a1_cases["items"]} == {"XXXX-0001", "XXXX-0003"}
    assert a2_cases["total"] == 2
    assert {item["masked_account"] for item in a2_cases["items"]} == {"XXXX-0004", "XXXX-0011"}
    assert a3_cases["total"] == 3
    assert {item["masked_account"] for item in a3_cases["items"]} == {"XXXX-0005", "XXXX-0007", "XXXX-0010"}
    assert all("account_number" not in item for item in a1_cases["items"])

    # Allocation history visibility matches case visibility.
    assert client.get(f"/cases/{ramesh_id}/allocations", headers=agent1_headers).status_code == 200
    assert client.get(f"/cases/{vikram_id}/allocations", headers=agent1_headers).status_code == 403

    # Workload summary reflects open cases and DPD buckets.
    workload = client.get("/allocation/workload", headers=l2_headers)
    assert workload.status_code == 200
    by_user = {row["username"]: row for row in workload.json()["agents"]}
    assert by_user["agent1"]["open_cases"] == 2
    assert by_user["agent1"]["dpd_buckets"]["90+"] == 1
    assert by_user["agent1"]["dpd_buckets"]["61-90"] == 1
    assert by_user["agent3"]["open_cases"] == 3
    assert by_user["agent3"]["dpd_buckets"]["90+"] == 2
    assert by_user["agent3"]["dpd_buckets"]["61-90"] == 1
    assert client.get("/allocation/unassigned", headers=l2_headers).json()["total"] == 0


def test_threshold_config_rbac_validation_and_auto_route(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Changing field_score_threshold changes routing; only L1_MANAGER/EXECUTIVE can access config."""
    agent_headers = _headers_for(db_session_factory, test_settings, "agent1")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    l1_headers = _headers_for(db_session_factory, test_settings, "l1manager")
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")

    assert client.get("/config/routing", headers=agent_headers).status_code == 403
    assert client.get("/config/routing", headers=l2_headers).status_code == 403
    assert client.put("/config/routing", headers=l2_headers, json={"field_score_threshold": 20}).status_code == 403

    get_cfg = client.get("/config/routing", headers=l1_headers)
    assert get_cfg.status_code == 200
    assert get_cfg.json()["field_score_threshold"] == 50
    assert get_cfg.json()["max_cases_per_agent"] == 25

    assert client.put("/config/routing", headers=exec_headers, json={"field_score_threshold": 101}).status_code == 422
    assert client.put("/config/routing", headers=exec_headers, json={"max_cases_per_agent": 0}).status_code == 422
    assert client.put("/config/routing", headers=exec_headers, json={}).status_code == 400

    # Lower threshold to 20 so Sneha (~21) routes to FIELD and gets allocated to agent2 via auto_route=true.
    update = client.put("/config/routing", headers=l1_headers, json={"field_score_threshold": 20})
    assert update.status_code == 200
    assert update.json()["field_score_threshold"] == 20

    sneha_csv = (
        CSV_HEADER
        + "DEMO-THR-1,Sneha Test,9822011223,s@demo.invalid,45 Rd,Nashik,Maharashtra,422001,mr,"
        "90000,6500,6500,1,12,2026-11-04,0\n"
    ).encode("utf-8")
    intake = _upload_csv(client, exec_headers, sneha_csv, auto_route=True)
    assert intake.status_code == 200
    assert intake.json()["allocation"]["routed_field"] == 1
    assert intake.json()["allocation"]["allocated"] == 1

    with db_session_factory() as session:
        agent2 = session.query(User).filter_by(username="agent2").one()
        case = _case_by_account(session, "DEMO-THR-1")
        assert case.channel == CaseChannel.FIELD
        assert case.assigned_agent_id == agent2.id

    # Raising threshold to 95 sends Ramesh (~92) to DIGITAL with no agent.
    assert client.put("/config/routing", headers=exec_headers, json={"field_score_threshold": 95}).status_code == 200
    ramesh_csv = (
        CSV_HEADER
        + "DEMO-THR-2,Ramesh Test,9876543210,r@demo.invalid,12 Rd,Pune,Maharashtra,411030,mr,"
        "250000,16000,48000,3,92,2026-08-21,1\n"
    ).encode("utf-8")
    intake2 = _upload_csv(client, exec_headers, ramesh_csv, auto_route=True)
    assert intake2.status_code == 200
    assert intake2.json()["allocation"]["routed_digital"] == 1
    assert intake2.json()["allocation"]["allocated"] == 0

    with db_session_factory() as session:
        case2 = _case_by_account(session, "DEMO-THR-2")
        assert case2.channel == CaseChannel.DIGITAL
        assert case2.status == CaseStatus.NEW
        assert case2.assigned_agent_id is None


def test_workload_balance_and_performance_tie_break(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Two agents covering one pin split cases evenly; equal workload breaks ties by performance score."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    with db_session_factory() as session:
        l2 = session.query(User).filter_by(username="l2manager").one()
        fast_hash = hash_password("Test@123", iterations=1000)
        twin = User(
            username="agent_pune_b",
            password_hash=fast_hash,
            full_name="Pune Twin Agent",
            role=UserRole.AGENT,
            manager_id=l2.id,
            pin_codes=["411030"],
            is_active=True,
        )
        session.add(twin)
        session.commit()
        agent1_id = session.query(User).filter_by(username="agent1").one().id
        twin_id = twin.id

    rows = [
        f"DEMO-BAL-{i},Borrower {i},980000000{i},b{i}@demo.invalid,{i} Rd,Pune,Maharashtra,411030,en,"
        f"200000,15000,50000,3,{95 - i},2026-08-10,1\n"
        for i in range(1, 5)
    ]
    csv_bytes = (CSV_HEADER + "".join(rows)).encode("utf-8")
    intake = _upload_csv(client, exec_headers, csv_bytes, auto_route=True)
    assert intake.status_code == 200
    assert intake.json()["allocation"]["allocated"] == 4

    with db_session_factory() as session:
        counts = {
            agent1_id: session.query(Case).filter_by(assigned_agent_id=agent1_id).count(),
            twin_id: session.query(Case).filter_by(assigned_agent_id=twin_id).count(),
        }
        assert counts == {agent1_id: 2, twin_id: 2}

    # Now close existing open cases so both have 0 open workload, give twin a 100% recovery history vs agent1 0%.
    with db_session_factory() as session:
        for case in session.query(Case).all():
            case.status = CaseStatus.CLOSED
        borrower = Borrower(
            full_name="Hist Borrower",
            phone="9800099999",
            city="Pune",
            state="Maharashtra",
            pin_code="411030",
            preferred_language="en",
        )
        session.add(borrower)
        session.flush()
        hist_acc = LoanAccount(
            account_number="DEMO-HIST-1",
            borrower_id=borrower.id,
            loan_amount=Decimal("100000.00"),
            emi_amount=Decimal("10000.00"),
            overdue_amount=Decimal("20000.00"),
            missed_emis=3,
            dpd=80,
            last_payment_date=date(2026, 9, 1),
        )
        session.add(hist_acc)
        session.flush()
        hist_case = Case(
            account_id=hist_acc.id,
            status=CaseStatus.PAID,
            channel=CaseChannel.FIELD,
            risk_score=80,
            assigned_agent_id=twin_id,
        )
        session.add(hist_case)
        session.flush()
        session.add(Allocation(case_id=hist_case.id, agent_id=twin_id, reason="seed history"))
        session.add(
            Payment(
                case_id=hist_case.id,
                amount=Decimal("20000.00"),
                mode=PaymentMode.LINK,
                idempotency_key="idem-perf-win",
                gateway_reference="GW-WIN",
                status=PaymentStatus.CONFIRMED,
                confirmed_at=datetime.now(timezone.utc),
            )
        )
        session.commit()

    tie_csv = (
        CSV_HEADER
        + "DEMO-TIE-1,Tie Case,9800088888,t@demo.invalid,1 Rd,Pune,Maharashtra,411030,en,"
        "200000,15000,50000,3,92,2026-08-10,1\n"
    ).encode("utf-8")
    assert _upload_csv(client, exec_headers, tie_csv, auto_route=True).status_code == 200
    with db_session_factory() as session:
        # twin_id has higher user id than agent1_id, so only performance score can make it win.
        assert _case_by_account(session, "DEMO-TIE-1").assigned_agent_id == twin_id


def test_capacity_limit_and_missing_pin_unassigned_reasons(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Full agents are skipped and uncovered pin codes remain unassigned with clear reasons."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    assert client.put("/config/routing", headers=exec_headers, json={"max_cases_per_agent": 1}).status_code == 200

    csv_bytes = (
        CSV_HEADER
        + "DEMO-CAP-1,High Pune,9811111111,c1@demo.invalid,1 Rd,Pune,Maharashtra,411030,en,200000,15000,50000,3,95,2026-08-01,2\n"
        + "DEMO-CAP-2,Second Pune,9822222222,c2@demo.invalid,2 Rd,Pune,Maharashtra,411030,en,200000,15000,45000,3,88,2026-08-15,1\n"
        + "DEMO-NOPIN-1,No Agent City,9833333333,c3@demo.invalid,3 Rd,Aurangabad,Maharashtra,431001,mr,200000,15000,40000,3,90,2026-08-10,1\n"
    ).encode("utf-8")

    intake = _upload_csv(client, exec_headers, csv_bytes, auto_route=True)
    assert intake.status_code == 200
    alloc_summary = intake.json()["allocation"]
    assert alloc_summary["routed_field"] == 3
    assert alloc_summary["allocated"] == 1
    reasons_by_pin = {item["pin_code"]: item["reason"] for item in alloc_summary["unassigned"]}
    assert reasons_by_pin == {
        "411030": "AGENTS_AT_CAPACITY",
        "431001": "NO_AGENT_FOR_PIN",
    }

    # Riskiest case (DPD 95) got the single open slot ahead of DPD 88.
    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        assert _case_by_account(session, "DEMO-CAP-1").assigned_agent_id == agent1.id
        assert _case_by_account(session, "DEMO-CAP-2").assigned_agent_id is None
        assert _case_by_account(session, "DEMO-NOPIN-1").assigned_agent_id is None

    unassigned = client.get("/allocation/unassigned", headers=exec_headers)
    assert unassigned.status_code == 200
    assert unassigned.json()["total"] == 2
    live_reasons = {item["pin_code"]: item["reason"] for item in unassigned.json()["items"]}
    assert live_reasons == {"411030": "AGENTS_AT_CAPACITY", "431001": "NO_AGENT_FOR_PIN"}


def test_reassign_guards_history_and_full_audit_chain(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Reassign enforces RBAC, team scope, and capacity, keeps history, and maintains valid PII-free audit chain."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    with db_session_factory() as session:
        l1 = session.query(User).filter_by(username="l1manager").one()
        fast_hash = hash_password("Test@123", iterations=1000)
        other_l2 = User(username="l2other", password_hash=fast_hash, full_name="Other L2", role=UserRole.L2_MANAGER, manager_id=l1.id, pin_codes=["411030"])
        session.add(other_l2)
        session.flush()
        other_agent = User(username="agent_other_team", password_hash=fast_hash, full_name="Other Agent", role=UserRole.AGENT, manager_id=other_l2.id, pin_codes=["411030"], is_active=True)
        inactive_agent = User(username="agent_inactive", password_hash=fast_hash, full_name="Inactive", role=UserRole.AGENT, manager_id=session.query(User).filter_by(username="l2manager").one().id, pin_codes=["411030"], is_active=False)
        session.add_all([other_agent, inactive_agent])
        session.commit()
        other_agent_id = other_agent.id
        inactive_agent_id = inactive_agent.id
        agent2_id = session.query(User).filter_by(username="agent2").one().id
        l2_id = session.query(User).filter_by(username="l2manager").one().id

    # Trigger CONFIG_CHANGED + ALLOCATION_FAILED + CASE_ROUTED + CASE_ALLOCATED.
    assert client.put("/config/routing", headers=exec_headers, json={"field_score_threshold": 50}).status_code == 200
    combo_csv = (
        CSV_HEADER
        + "DEMO-ACC-0001,Ramesh Patil,9876543210,ramesh.patil@demo.invalid,12 Sadashiv Peth,Pune,Maharashtra,411030,mr,250000,16000,48000,3,92,2026-08-21,1\n"
        + "DEMO-ACC-0002,Sneha Kulkarni,9822011223,sneha.kulkarni@demo.invalid,45 College Road,Nashik,Maharashtra,422001,mr,90000,6500,6500,1,12,2026-11-04,0\n"
        + "DEMO-NOPIN-99,Uncovered Pin,9844444444,u@demo.invalid,5 Rd,Satara,Maharashtra,415001,mr,200000,12000,40000,3,85,2026-08-20,1\n"
    ).encode("utf-8")
    assert _upload_csv(client, l2_headers, combo_csv, auto_route=True).status_code == 200

    with db_session_factory() as session:
        ramesh_id = _case_by_account(session, "DEMO-ACC-0001").id

    # Blocked for agents, outside team, inactive target, and non-agent target.
    assert client.post(f"/cases/{ramesh_id}/reassign", headers=agent1_headers, json={"agent_id": agent2_id, "reason": "nope"}).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/reassign", headers=l2_headers, json={"agent_id": other_agent_id, "reason": "cross team"}).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/reassign", headers=l2_headers, json={"agent_id": inactive_agent_id, "reason": "inactive"}).status_code == 400
    assert client.post(f"/cases/{ramesh_id}/reassign", headers=l2_headers, json={"agent_id": l2_id, "reason": "manager not agent"}).status_code == 400

    # Valid manager reassignment appends a second immutable row.
    reassign_resp = client.post(
        f"/cases/{ramesh_id}/reassign",
        headers=l2_headers,
        json={"agent_id": agent2_id, "reason": "Agent1 on field leave"},
    )
    assert reassign_resp.status_code == 200
    assert reassign_resp.json()["agent_id"] == agent2_id

    history = client.get(f"/cases/{ramesh_id}/allocations", headers=l2_headers)
    assert history.status_code == 200
    items = history.json()["items"]
    assert len(items) == 2
    assert items[0]["agent_username"] == "agent1"
    assert items[1]["agent_username"] == "agent2"
    assert items[1]["reason"] == "Agent1 on field leave"

    # Reassigning to an agent at max capacity returns 409.
    assert client.put("/config/routing", headers=exec_headers, json={"max_cases_per_agent": 1}).status_code == 200
    with db_session_factory() as session:
        agent1_id = session.query(User).filter_by(username="agent1").one().id
        nopin_id = _case_by_account(session, "DEMO-NOPIN-99").id
        # Give agent1 one open case to fill capacity=1.
        client.post(f"/cases/{nopin_id}/reassign", headers=l2_headers, json={"agent_id": agent1_id, "reason": "cover pin"})
    full_resp = client.post(f"/cases/{ramesh_id}/reassign", headers=l2_headers, json={"agent_id": agent1_id, "reason": "over cap"})
    assert full_resp.status_code == 409

    # Audit events present, hash chain verifies, and zero borrower PII in details.
    with db_session_factory() as session:
        logs = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        actions = {row.action for row in logs}
        assert {
            "CASE_ROUTED",
            "CASE_ALLOCATED",
            "CASE_REASSIGNED",
            "ALLOCATION_FAILED",
            "CONFIG_CHANGED",
        }.issubset(actions)

        valid, broken_id = verify_audit_chain(session)
        assert valid is True
        assert broken_id is None

        for row in logs:
            blob = json.dumps(row.details or {})
            for pii in (
                "Ramesh Patil",
                "9876543210",
                "ramesh.patil@demo.invalid",
                "DEMO-ACC-0001",
                "Sneha Kulkarni",
                "9822011223",
                "sneha.kulkarni@demo.invalid",
                "DEMO-ACC-0002",
            ):
                assert pii not in blob
