"""Tests for Module 9B strict AGENT-only sync token scoping, expiry, revocation, and offline sync."""

from __future__ import annotations

import sys
import uuid
from datetime import timedelta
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
from app.core.security import create_access_token, create_sync_token  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module9b-sync-token"
TEST_PASSWORD = "TestPassword@123"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
        sync_token_hours=8,
        environment="test",
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_sync_token.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        seed_users(session, password=TEST_PASSWORD)
    yield factory
    engine.dispose()


@pytest.fixture()
def client(db_session_factory, test_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    def _override_db():
        with db_session_factory() as session:
            yield session

    app_main.app.dependency_overrides[get_db] = _override_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app_main.app) as c:
        yield c
    app_main.app.dependency_overrides.clear()


def _seed_case_for_agent1(client: TestClient, factory, settings: Settings) -> int:
    with factory() as session:
        exec_u = session.query(User).filter_by(username="exec").one()
        exec_tok = create_access_token(user_id=exec_u.id, role=exec_u.role, settings=settings)
    resp = client.post(
        "/cases/intake?auto_route=true",
        headers={"Authorization": f"Bearer {exec_tok}"},
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )
    assert resp.status_code == 200
    with factory() as session:
        case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0001")
            .one()
        )
        return case.id


def test_sync_token_issued_only_for_agents_and_blocked_everywhere_except_sync_batch(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    case_id = _seed_case_for_agent1(client, db_session_factory, test_settings)

    # Manager login does NOT receive a sync token.
    mgr_login = client.post("/auth/login", json={"username": "l2manager", "password": TEST_PASSWORD})
    assert mgr_login.status_code == 200
    assert mgr_login.json()["sync_token"] is None
    assert mgr_login.json()["sync_expires_in"] is None

    # Agent login receives both 15-min access token and 8-hour sync token.
    agent_login = client.post("/auth/login", json={"username": "agent1", "password": TEST_PASSWORD})
    assert agent_login.status_code == 200
    data = agent_login.json()
    assert data["expires_in"] == 15 * 60
    assert data["sync_expires_in"] == 8 * 3600
    sync_token = data["sync_token"]
    assert isinstance(sync_token, str) and len(sync_token) > 20
    sync_headers = {"Authorization": f"Bearer {sync_token}"}

    # Sync token is REJECTED on /auth/refresh and every other endpoint.
    blocked_calls = [
        ("POST", "/auth/refresh"),
        ("GET", "/auth/me"),
        ("GET", "/cases"),
        ("GET", f"/cases/{case_id}"),
        ("POST", f"/cases/{case_id}/reveal-contact"),
        ("GET", f"/cases/{case_id}/payments"),
        ("GET", f"/cases/{case_id}/notes"),
        ("GET", f"/cases/{case_id}/next-actions"),
        ("POST", f"/cases/{case_id}/score-override"),
        ("POST", f"/cases/{case_id}/score-override/revoke"),
        ("GET", "/agent/summary"),
        ("GET", "/agent/progress"),
        ("GET", "/audit"),
        ("GET", "/learning/outcomes"),
        ("GET", "/learning/suggestions"),
        ("POST", "/learning/run"),
    ]
    for method, path in blocked_calls:
        res = client.request(method, path, headers=sync_headers, json={} if method == "POST" else None)
        assert res.status_code == 401, f"Sync token should be rejected on {method} {path}, got {res.status_code}"

    # Sync token cannot be created for non-AGENT roles.
    with pytest.raises(ValueError, match="AGENT"):
        create_sync_token(user_id=1, role=UserRole.L2_MANAGER, settings=test_settings)

    # Sync token DOES sync offline outbox actions via POST /sync/batch even after access_token expired.
    sync_resp = client.post(
        "/sync/batch",
        headers=sync_headers,
        json={
            "actions": [
                {
                    "client_action_id": str(uuid.uuid4()),
                    "type": "CALL",
                    "case_id": case_id,
                    "payload": {"outcome": "No answer", "notes": "Synced with sync token"},
                }
            ]
        },
    )
    assert sync_resp.status_code == 200
    assert sync_resp.json()["applied"] == 1


def test_sync_token_expiry_and_logout_revocation(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    case_id = _seed_case_for_agent1(client, db_session_factory, test_settings)

    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        agent2 = session.query(User).filter_by(username="agent2").one()
        expired_sync = create_sync_token(
            user_id=agent1.id,
            role=agent1.role,
            settings=test_settings,
            expires_delta=timedelta(seconds=-10),
        )
        agent2_sync = create_sync_token(user_id=agent2.id, role=agent2.role, settings=test_settings)

    # Expired sync token -> 401.
    exp_resp = client.post(
        "/sync/batch",
        headers={"Authorization": f"Bearer {expired_sync}"},
        json={"actions": []},
    )
    assert exp_resp.status_code == 401

    # Login agent1, try to revoke agent2's sync token (must NOT revoke agent2's token!), then revoke own.
    login = client.post("/auth/login", json={"username": "agent1", "password": TEST_PASSWORD}).json()
    a1_access = login["access_token"]
    a1_sync = login["sync_token"]

    cross_logout = client.post(
        "/auth/logout",
        headers={"Authorization": f"Bearer {a1_access}"},
        json={"sync_token": agent2_sync},
    )
    assert cross_logout.status_code == 200

    # agent2's sync token must STILL work!
    a2_still_ok = client.post(
        "/sync/batch",
        headers={"Authorization": f"Bearer {agent2_sync}"},
        json={"actions": []},
    )
    assert a2_still_ok.status_code == 200

    # Now log out agent1 passing agent1's own sync token -> both access and sync tokens revoked!
    login2 = client.post("/auth/login", json={"username": "agent1", "password": TEST_PASSWORD}).json()
    logout2 = client.post(
        "/auth/logout",
        headers={"Authorization": f"Bearer {login2['access_token']}"},
        json={"sync_token": login2["sync_token"]},
    )
    assert logout2.status_code == 200
    assert client.post(
        "/sync/batch",
        headers={"Authorization": f"Bearer {login2['sync_token']}"},
        json={"actions": []},
    ).status_code == 401

    # Logout using only sync_token as Bearer (when access_token already expired offline) also revokes it.
    assert client.post(
        "/auth/logout",
        headers={"Authorization": f"Bearer {a1_sync}"},
    ).status_code == 200
    assert client.post(
        "/sync/batch",
        headers={"Authorization": f"Bearer {a1_sync}"},
        json={"actions": []},
    ).status_code == 401
