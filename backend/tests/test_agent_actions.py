"""Tests for Module 5 CORS, agent visits, call logs, case timeline, and agent summary."""

from __future__ import annotations

import json
import sys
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
from app.core.security import create_access_token  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.engagement import ContactAttempt, Visit  # noqa: E402
from app.models.enums import CaseStatus, ContactChannel, ContactStatus  # noqa: E402
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module5-only"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
        cors_origins="http://localhost:5173,http://127.0.0.1:5173",
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Create an isolated SQLite DB with demo users and routed sample cases."""
    db_path = tmp_path / "test_module5.db"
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
    assert resp.json()["allocation"]["allocated"] == 7


def _case_id(db_session_factory, account_number: str) -> int:
    with db_session_factory() as session:
        case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == account_number)
            .one()
        )
        return case.id


def test_cors_preflight_allows_configured_dev_origin(client: TestClient) -> None:
    """CORS allows configured Vite dev origins and does not reflect unknown origins."""
    allowed = client.options(
        "/auth/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client.options(
        "/auth/login",
        headers={
            "Origin": "https://evil.example.invalid",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None


def test_visit_checkin_ownership_gps_validation_and_status_transition(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Only the assigned agent can check in; valid GPS moves ASSIGNED -> IN_PROGRESS."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")  # agent1
    priya_id = _case_id(db_session_factory, "DEMO-ACC-0004")  # agent2

    valid_payload = {
        "latitude": 18.5089,
        "longitude": 73.8505,
        "outcome": "Borrower met",
        "notes": "Requested callback tomorrow morning.",
    }

    # Managers and other agents are blocked (403).
    assert client.post(f"/cases/{ramesh_id}/visits", headers=l2_headers, json=valid_payload).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/visits", headers=agent2_headers, json=valid_payload).status_code == 403
    assert client.post(f"/cases/{priya_id}/visits", headers=agent1_headers, json=valid_payload).status_code == 403

    # GPS bounds and blank outcome validation.
    for bad in (
        {**valid_payload, "latitude": 91.0},
        {**valid_payload, "latitude": -90.1},
        {**valid_payload, "longitude": 180.1},
        {**valid_payload, "longitude": -181.0},
        {**valid_payload, "outcome": "   "},
    ):
        assert client.post(f"/cases/{ramesh_id}/visits", headers=agent1_headers, json=bad).status_code == 422

    # First check-in persists UTC timestamp + GPS and transitions ASSIGNED -> IN_PROGRESS.
    created = client.post(f"/cases/{ramesh_id}/visits", headers=agent1_headers, json=valid_payload)
    assert created.status_code == 200
    body = created.json()
    assert body["case_id"] == ramesh_id
    assert body["case_status"] == CaseStatus.IN_PROGRESS.value
    assert body["latitude"] == pytest.approx(18.5089)
    assert body["longitude"] == pytest.approx(73.8505)
    assert body["checkin_time"]

    with db_session_factory() as session:
        case = session.get(Case, ramesh_id)
        assert case is not None and case.status == CaseStatus.IN_PROGRESS
        assert session.query(Visit).filter_by(case_id=ramesh_id).count() == 1


def test_call_log_timeline_order_summary_and_audit_chain(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Call logging enforces ownership, timeline merges chronologically, summary updates, audit verifies."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")

    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")
    priya_id = _case_id(db_session_factory, "DEMO-ACC-0004")

    # Call ownership guard + blank outcome rejection.
    call_body = {"outcome": "Spoke with borrower", "notes": "Confirmed address for follow-up."}
    assert client.post(f"/cases/{ramesh_id}/calls", headers=l2_headers, json=call_body).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/calls", headers=agent2_headers, json=call_body).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/calls", headers=agent1_headers, json={"outcome": " "}).status_code == 422

    # Non-agent cannot read /agent/summary.
    assert client.get("/agent/summary", headers=l2_headers).status_code == 403

    # Log a visit then a call for Ramesh (agent1).
    visit_resp = client.post(
        f"/cases/{ramesh_id}/visits",
        headers=agent1_headers,
        json={"latitude": 18.51, "longitude": 73.85, "outcome": "Doorstep check-in"},
    )
    assert visit_resp.status_code == 200

    call_resp = client.post(f"/cases/{ramesh_id}/calls", headers=agent1_headers, json=call_body)
    assert call_resp.status_code == 200
    assert call_resp.json()["channel"] == ContactChannel.CALL.value
    assert call_resp.json()["status"] == ContactStatus.SENT.value

    with db_session_factory() as session:
        stored = session.query(ContactAttempt).filter_by(case_id=ramesh_id).one()
        assert stored.channel == ContactChannel.CALL

    # Summary reflects agent1's 2 open high-risk cases, 1 visit today, 1 call today.
    summary = client.get("/agent/summary", headers=agent1_headers)
    assert summary.status_code == 200
    assert summary.json() == {
        "open_cases": 2,
        "high_risk_count": 2,
        "visits_today": 1,
        "calls_today": 1,
    }

    # Timeline visibility guard matches GET /cases/{id}.
    assert client.get(f"/cases/{priya_id}/timeline", headers=agent1_headers).status_code == 403
    assert client.get("/cases/999999/timeline", headers=agent1_headers).status_code == 404

    timeline = client.get(f"/cases/{ramesh_id}/timeline", headers=agent1_headers)
    assert timeline.status_code == 200
    items = timeline.json()["items"]
    event_types = [item["event_type"] for item in items]
    assert {"SCORE", "ALLOCATION", "VISIT", "CALL"}.issubset(set(event_types))

    timestamps = [item["timestamp"] for item in items]
    assert timestamps == sorted(timestamps)
    assert event_types.index("SCORE") < event_types.index("VISIT") < event_types.index("CALL")

    # Audit events logged with no PII or freeform notes, and hash chain verifies.
    with db_session_factory() as session:
        logs = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        actions = {row.action for row in logs}
        assert {"VISIT_CHECKIN", "CALL_LOGGED"}.issubset(actions)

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
                "Confirmed address for follow-up.",
            ):
                assert pii not in blob
