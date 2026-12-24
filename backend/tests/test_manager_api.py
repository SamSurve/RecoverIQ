"""Tests for Module 8A manager API additions: agents, settings, reclassify, search, and escalations."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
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
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module8a-only"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="development",
        secret_key=TEST_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Create an isolated SQLite DB seeded with the 6 demo users."""
    db_path = tmp_path / "test_module8a.db"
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


def _seed_sample_cases(client: TestClient, headers: dict[str, str], auto_route: bool = True) -> None:
    url = "/cases/intake?auto_route=true" if auto_route else "/cases/intake"
    resp = client.post(
        url,
        headers=headers,
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )
    assert resp.status_code == 200


def _assert_clean_audit_no_pii(db_session_factory) -> list[AuditLog]:
    with db_session_factory() as session:
        ok, bad_id = verify_audit_chain(session)
        assert ok is True, f"Audit chain broken at id={bad_id}"
        rows = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        blob = json.dumps([r.details for r in rows]).lower()
        for leak in (
            "9876543210",
            "9822011223",
            "ramesh.patil@demo.invalid",
            "sneha.kulkarni@demo.invalid",
            "sadashiv peth",
            "college road",
            "ramesh patil",
            "sneha kulkarni",
        ):
            assert leak not in blob, f"Unexpected PII leaked in audit details: {leak}"
        return rows


def test_get_agents_role_checks_scoping_and_no_contact_details(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """GET /agents enforces manager-only access, team scope, workload counts, and omits PII."""
    agent_headers = _headers_for(db_session_factory, test_settings, "agent1")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")

    assert client.get("/agents", headers=agent_headers).status_code == 403

    # Add an external L2 + agent outside l2manager's tree, plus an inactive agent under l2manager.
    with db_session_factory() as session:
        l1 = session.query(User).filter_by(username="l1manager").one()
        l2 = session.query(User).filter_by(username="l2manager").one()
        other_l2 = User(
            username="l2other",
            password_hash=hash_password("TestPassword@123"),
            full_name="Other L2 Manager",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
            pin_codes=["500001"],
            is_active=True,
        )
        session.add(other_l2)
        session.flush()
        other_agent = User(
            username="agent_other",
            password_hash=hash_password("TestPassword@123"),
            full_name="Other Team Agent",
            role=UserRole.AGENT,
            manager_id=other_l2.id,
            pin_codes=["500001"],
            is_active=True,
        )
        inactive_agent = User(
            username="agent_inactive",
            password_hash=hash_password("TestPassword@123"),
            full_name="Inactive Agent",
            role=UserRole.AGENT,
            manager_id=l2.id,
            pin_codes=["411030"],
            is_active=False,
        )
        session.add_all([other_agent, inactive_agent])
        session.commit()

    _seed_sample_cases(client, exec_headers, auto_route=True)

    l2_resp = client.get("/agents", headers=l2_headers)
    assert l2_resp.status_code == 200
    body = l2_resp.json()
    usernames = {item["username"] for item in body["items"]}
    assert usernames == {"agent1", "agent2", "agent3", "agent_inactive"}
    assert "agent_other" not in usernames
    assert body["total"] == 4

    for item in body["items"]:
        assert set(item.keys()) == {
            "id",
            "username",
            "full_name",
            "pin_codes",
            "is_active",
            "open_cases",
            "capacity",
        }
        assert item["capacity"] == 25
    by_user = {item["username"]: item for item in body["items"]}
    assert by_user["agent_inactive"]["is_active"] is False
    assert by_user["agent1"]["open_cases"] >= 1

    exec_resp = client.get("/agents", headers=exec_headers)
    assert exec_resp.status_code == 200
    assert "agent_other" in {item["username"] for item in exec_resp.json()["items"]}


def test_config_settings_rbac_validation_unknown_keys_and_audit(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """GET/PUT /config/settings enforces roles, strict range/type checks, unknown-key rejection, and audit."""
    agent_headers = _headers_for(db_session_factory, test_settings, "agent1")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    l1_headers = _headers_for(db_session_factory, test_settings, "l1manager")
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")

    # AGENT cannot read or write.
    assert client.get("/config/settings", headers=agent_headers).status_code == 403
    assert client.put("/config/settings", headers=agent_headers, json={"field_score_threshold": 60}).status_code == 403

    # L2_MANAGER can read, cannot write.
    l2_read = client.get("/config/settings", headers=l2_headers)
    assert l2_read.status_code == 200
    defaults = l2_read.json()
    assert defaults == {
        "field_score_threshold": 50,
        "max_cases_per_agent": 25,
        "default_missed_emis": 3,
        "quiet_hours_start": "20:00",
        "quiet_hours_end": "08:00",
        "max_contacts_per_week": 3,
        "promise_max_days": 14,
        "promise_grace_hours": 24,
        "payment_link_ttl_hours": 72,
        "learning_min_cases": 20,
        "learning_retention_days": 365,
        "cost_per_visit": "250",
        "cost_per_nudge": "2",
        "cost_per_call": "15",
        "route_max_stops": 25,
        "route_risk_weight": "1.0",
        "route_distance_weight": "1.0",
        "is_production": False,
    }
    assert client.put("/config/settings", headers=l2_headers, json={"field_score_threshold": 60}).status_code == 403

    # Unknown keys rejected.
    unknown_resp = client.put("/config/settings", headers=l1_headers, json={"secret_key": "nope"})
    assert unknown_resp.status_code == 422

    # Empty update body rejected.
    empty_resp = client.put("/config/settings", headers=l1_headers, json={})
    assert empty_resp.status_code == 400

    # Out-of-range, bad HH:MM, float, string, and bool rejected.
    bad_payloads = [
        {"field_score_threshold": -1},
        {"field_score_threshold": 101},
        {"max_cases_per_agent": 0},
        {"max_cases_per_agent": 201},
        {"default_missed_emis": 0},
        {"default_missed_emis": 13},
        {"quiet_hours_start": "24:00"},
        {"quiet_hours_start": "8:00"},
        {"quiet_hours_end": "19:60"},
        {"max_contacts_per_week": 22},
        {"promise_max_days": 61},
        {"promise_grace_hours": 169},
        {"payment_link_ttl_hours": 721},
        {"field_score_threshold": True},
        {"max_cases_per_agent": "30"},
        {"promise_max_days": 14.5},
    ]
    for bad in bad_payloads:
        resp = client.put("/config/settings", headers=l1_headers, json=bad)
        assert resp.status_code == 422, f"Expected 422 for {bad}, got {resp.status_code}: {resp.text}"

    # Valid update by L1_MANAGER succeeds for all 9 keys and writes CONFIG_CHANGED audit rows.
    update_payload = {
        "field_score_threshold": 65,
        "max_cases_per_agent": 40,
        "default_missed_emis": 2,
        "quiet_hours_start": "21:00",
        "quiet_hours_end": "07:30",
        "max_contacts_per_week": 5,
        "promise_max_days": 21,
        "promise_grace_hours": 36,
        "payment_link_ttl_hours": 48,
    }
    ok_resp = client.put("/config/settings", headers=l1_headers, json=update_payload)
    assert ok_resp.status_code == 200
    updated = ok_resp.json()
    for key, val in update_payload.items():
        assert updated[key] == val

    # EXECUTIVE can also read/write.
    exec_update = client.put("/config/settings", headers=exec_headers, json={"promise_max_days": 15})
    assert exec_update.status_code == 200
    assert exec_update.json()["promise_max_days"] == 15

    audit_rows = _assert_clean_audit_no_pii(db_session_factory)
    cfg_rows = [r for r in audit_rows if r.action == "CONFIG_CHANGED"]
    assert len(cfg_rows) == 10
    changed_keys = {r.details["key"] for r in cfg_rows}
    assert changed_keys == set(update_payload.keys())
    first_threshold = next(r for r in cfg_rows if r.details["key"] == "field_score_threshold")
    assert first_threshold.details["old_value"] == "50"
    assert first_threshold.details["new_value"] == "65"


def test_config_reclassify_defaults_and_audit(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """POST /config/reclassify updates is_default across all cases, checks RBAC, and audits counts."""
    agent_headers = _headers_for(db_session_factory, test_settings, "agent1")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    l1_headers = _headers_for(db_session_factory, test_settings, "l1manager")
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")

    _seed_sample_cases(client, exec_headers, auto_route=False)

    assert client.post("/config/reclassify", headers=agent_headers).status_code == 403
    assert client.post("/config/reclassify", headers=l2_headers).status_code == 403

    # Initially default_missed_emis=3 -> sample CSV rows with missed_emis=2 (Kavita, Neha) are False.
    with db_session_factory() as session:
        before_defaults = session.query(Case).filter(Case.is_default.is_(True)).count()
        two_missed = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.missed_emis == 2)
            .count()
        )
    assert two_missed == 2

    # Change default_missed_emis to 2, then run reclassify.
    assert client.put("/config/settings", headers=l1_headers, json={"default_missed_emis": 2}).status_code == 200
    reclass = client.post("/config/reclassify", headers=l1_headers)
    assert reclass.status_code == 200
    summary = reclass.json()
    assert summary["threshold"] == 2
    assert summary["evaluated"] == 12
    assert summary["changed"] == 2
    assert summary["marked_default"] == 2
    assert summary["cleared_default"] == 0

    with db_session_factory() as session:
        after_defaults = session.query(Case).filter(Case.is_default.is_(True)).count()
    assert after_defaults == before_defaults + 2

    # Re-running without changes reports 0 changed.
    rerun = client.post("/config/reclassify", headers=exec_headers)
    assert rerun.status_code == 200
    assert rerun.json()["changed"] == 0

    audit_rows = _assert_clean_audit_no_pii(db_session_factory)
    reclass_audits = [r for r in audit_rows if r.action == "DEFAULTS_RECLASSIFIED"]
    assert len(reclass_audits) == 2
    assert reclass_audits[0].details["changed"] == 2


def test_cases_search_filters_sorting_and_metadata(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """GET /cases supports role-scoped q search, channel/risk_band filters, sorting, and list metadata."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")

    _seed_sample_cases(client, exec_headers, auto_route=True)

    with db_session_factory() as session:
        ramesh_case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0001")
            .one()
        )
        sneha_case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0002")
            .one()
        )
        ramesh_id = ramesh_case.id
        sneha_id = sneha_case.id

    # Search by borrower name.
    by_name = client.get("/cases?q=ramesh", headers=l2_headers)
    assert by_name.status_code == 200
    items = by_name.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == ramesh_id
    assert items[0]["case_reference"] == f"CASE-{ramesh_id:04d}"
    assert items[0]["masked_account"] == "XXXX-0001"
    assert items[0]["assigned_agent_name"] == "Agent One Demo"
    assert items[0]["channel"] == "FIELD"
    assert "last_activity_at" in items[0] and items[0]["last_activity_at"]

    # Search by masked case reference.
    by_ref = client.get(f"/cases?q=CASE-{ramesh_id:04d}", headers=l2_headers)
    assert by_ref.status_code == 200
    assert [i["id"] for i in by_ref.json()["items"]] == [ramesh_id]

    # Search by masked account suffix.
    by_masked = client.get("/cases?q=XXXX-0002", headers=l2_headers)
    assert by_masked.status_code == 200
    assert [i["id"] for i in by_masked.json()["items"]] == [sneha_id]

    # Role scoping: agent1 cannot find Sneha (unassigned digital case) via q search.
    agent_search = client.get("/cases?q=Sneha", headers=agent1_headers)
    assert agent_search.status_code == 200
    assert agent_search.json()["total"] == 0

    # Channel & risk_band filters.
    digital = client.get("/cases?channel=DIGITAL", headers=l2_headers)
    assert digital.status_code == 200
    assert digital.json()["total"] >= 1
    assert all(i["channel"] == "DIGITAL" for i in digital.json()["items"])

    high = client.get("/cases?risk_band=HIGH", headers=l2_headers)
    assert high.status_code == 200
    assert all(i["score_band"] == "HIGH" for i in high.json()["items"])

    # Sorting by dpd ascending.
    asc_dpd = client.get("/cases?sort_by=dpd&sort_dir=asc&page_size=20", headers=l2_headers)
    assert asc_dpd.status_code == 200
    dpds = [i["dpd"] for i in asc_dpd.json()["items"]]
    assert dpds == sorted(dpds)


def test_escalations_include_score_delta_and_acknowledgement(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """GET /escalations returns score_before, score_after, masked refs, and acknowledgement metadata."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    _seed_sample_cases(client, exec_headers, auto_route=True)

    with db_session_factory() as session:
        ramesh = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0001")
            .one()
        )
        ramesh_id = ramesh.id
        score_before = ramesh.risk_score

    # Create an OPEN promise due tomorrow and advance past grace deadline.
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date()
    create_resp = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={"promised_date": tomorrow.isoformat(), "promised_amount": "48000.00"},
    )
    assert create_resp.status_code == 200

    check_at = datetime.combine(tomorrow + timedelta(days=3), datetime.min.time(), tzinfo=timezone.utc)
    check_resp = client.post(
        "/promises/check",
        headers=l2_headers,
        json={"at": check_at.isoformat()},
    )
    assert check_resp.status_code == 200
    assert check_resp.json()["broken"] == 1

    esc_before = client.get("/escalations", headers=l2_headers)
    assert esc_before.status_code == 200
    esc_item = esc_before.json()["items"][0]
    assert esc_item["case_id"] == ramesh_id
    assert esc_item["case_reference"] == f"CASE-{ramesh_id:04d}"
    assert esc_item["masked_account"] == "XXXX-0001"
    assert esc_item["score_before"] == score_before
    assert esc_item["score_after"] > score_before
    assert esc_item["acknowledged_by"] is None
    assert esc_item["acknowledged_at"] is None

    ack_resp = client.post(
        f"/escalations/{ramesh_id}/acknowledge",
        headers=l2_headers,
        json={"next_action": "RE-VISIT", "note": "Senior agent revisit scheduled"},
    )
    assert ack_resp.status_code == 200

    esc_after = client.get("/escalations", headers=l2_headers)
    assert esc_after.status_code == 200
    ack_item = esc_after.json()["items"][0]
    assert ack_item["next_action"] == "RE-VISIT"
    assert ack_item["acknowledged_by"] == "l2manager"
    assert ack_item["acknowledged_by_name"] == "L2 Manager Demo"
    assert ack_item["acknowledged_at"] is not None
    assert ack_item["case_status"] != "PAID"
    assert ack_item["case_status"] != "CLOSED"

    _assert_clean_audit_no_pii(db_session_factory)
