"""Tests for Module 2 authentication, lockout, refresh, revocation, RBAC, and audit chain."""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine  # noqa: E402
from app.core.database import get_db, init_db, utc_now  # noqa: E402
from app.core.security import (  # noqa: E402
    create_access_token,
    get_visible_user_ids,
    has_role_or_higher,
    verify_password,
)
from app.models.enums import UserRole  # noqa: E402
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import User  # noqa: E402
from app.services.audit import log_action, sanitize_details, verify_audit_chain  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

TEST_SECRET = "test-secret-key-for-recoveriq-module2-only"
TEST_PASSWORD = "TestPassword@123"


@pytest.fixture()
def test_settings() -> Settings:
    """Return isolated auth settings without depending on a local .env file."""
    return Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
        max_failed_logins=5,
        lockout_minutes=15,
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Create an isolated SQLite DB seeded with the 5 demo hierarchy users."""
    db_path = tmp_path / "test_auth.db"
    engine = create_test_engine(db_path)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        seed_users(session, password=TEST_PASSWORD)
    yield factory
    engine.dispose()


@pytest.fixture()
def client(db_session_factory, test_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    """Yield a FastAPI TestClient wired to the isolated DB and test settings."""
    # Prevent app lifespan from touching the real demo DB during tests.
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    def _override_get_db():
        with db_session_factory() as session:
            yield session

    app_main.app.dependency_overrides[get_db] = _override_get_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app_main.app) as test_client:
        yield test_client
    app_main.app.dependency_overrides.clear()


def _login(client: TestClient, username: str, password: str = TEST_PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_settings_rejects_short_or_blank_secret() -> None:
    """SECRET_KEY must be present and at least 16 non-whitespace characters."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, secret_key="short")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, secret_key=" " * 24)


def test_seed_users_is_idempotent_and_uses_pbkdf2(db_session_factory) -> None:
    """Running seed_users twice creates exactly 6 users with PBKDF2-SHA256 hashes."""
    with db_session_factory() as session:
        second = seed_users(session, password=TEST_PASSWORD)
        assert all(status == "existing" for status in second.values())
        users = session.query(User).all()
        assert len(users) == 6
        for user in users:
            assert user.password_hash.startswith("pbkdf2_sha256$")
            assert verify_password(TEST_PASSWORD, user.password_hash)
            assert not verify_password("Wrong@123", user.password_hash)


def test_login_success_and_wrong_password_generic_error(client: TestClient) -> None:
    """Valid credentials return token + user summary; unknown user and bad password match."""
    ok = _login(client, "agent1")
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    assert body["user"]["username"] == "agent1"
    assert body["user"]["role"] == "AGENT"
    assert "password_hash" not in body["user"]

    bad_pw = _login(client, "agent1", "WrongPassword!")
    bad_user = _login(client, "nonexistent_user", "WrongPassword!")
    assert bad_pw.status_code == 401
    assert bad_user.status_code == 401
    assert bad_pw.json()["detail"] == bad_user.json()["detail"] == "Invalid username or password."


def test_lockout_after_five_failed_attempts_and_reset_on_expiry(
    client: TestClient,
    db_session_factory,
) -> None:
    """5 wrong logins lock the account for 15 minutes and refuse even the right password."""
    for attempt in range(4):
        resp = _login(client, "agent2", f"WrongPass-{attempt}")
        assert resp.status_code == 401

    fifth = _login(client, "agent2", "WrongPass-final")
    assert fifth.status_code == 423
    assert "locked" in fifth.json()["detail"].lower()

    # Even the correct password must be refused while locked.
    refused = _login(client, "agent2", TEST_PASSWORD)
    assert refused.status_code == 423

    # Once lockout expires, valid login succeeds and resets failed_login_count.
    with db_session_factory() as session:
        user = session.query(User).filter_by(username="agent2").one()
        assert user.failed_login_count == 5
        user.locked_until = utc_now() - timedelta(seconds=1)
        session.commit()

    recovered = _login(client, "agent2", TEST_PASSWORD)
    assert recovered.status_code == 200
    with db_session_factory() as session:
        user = session.query(User).filter_by(username="agent2").one()
        assert user.failed_login_count == 0
        assert user.locked_until is None


def test_me_logout_revocation_expired_and_refresh(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Token works on /auth/me, fails after logout, rejects expired tokens, and refreshes."""
    assert client.get("/auth/me").status_code == 401

    login_resp = _login(client, "l2manager")
    token = login_resp.json()["access_token"]

    me_resp = client.get("/auth/me", headers=_auth_headers(token))
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "l2manager"

    # Refresh issues a distinct valid token.
    refresh_resp = client.post("/auth/refresh", headers=_auth_headers(token))
    assert refresh_resp.status_code == 200
    refreshed_token = refresh_resp.json()["access_token"]
    assert refreshed_token != token
    assert client.get("/auth/me", headers=_auth_headers(refreshed_token)).status_code == 200

    # Logout revokes the token immediately.
    logout_resp = client.post("/auth/logout", headers=_auth_headers(token))
    assert logout_resp.status_code == 200
    assert client.get("/auth/me", headers=_auth_headers(token)).status_code == 401
    assert client.post("/auth/refresh", headers=_auth_headers(token)).status_code == 401

    # Expired token must be rejected on both /auth/me and /auth/refresh.
    with db_session_factory() as session:
        user = session.query(User).filter_by(username="l2manager").one()
        expired_token = create_access_token(
            user_id=user.id,
            role=user.role,
            settings=test_settings,
            expires_delta=timedelta(seconds=-5),
        )
    assert client.get("/auth/me", headers=_auth_headers(expired_token)).status_code == 401
    assert client.post("/auth/refresh", headers=_auth_headers(expired_token)).status_code == 401

    # Tampered token rejected.
    assert client.get("/auth/me", headers=_auth_headers(refreshed_token + "x")).status_code == 401


def test_role_guards_hierarchy_and_team_tree(client: TestClient, db_session_factory) -> None:
    """RBAC routes enforce role boundaries and team-tree visibility matches manager_id."""
    tokens = {
        username: _login(client, username).json()["access_token"]
        for username in ("agent1", "l2manager", "l1manager", "exec")
    }

    # Agent: /agent ok, /manager & /executive forbidden.
    assert client.get("/auth/test/agent", headers=_auth_headers(tokens["agent1"])).status_code == 200
    assert client.get("/auth/test/manager", headers=_auth_headers(tokens["agent1"])).status_code == 403
    assert client.get("/auth/test/executive", headers=_auth_headers(tokens["agent1"])).status_code == 403

    # L2 Manager: /agent & /manager ok (sees self + 3 agents = 4), /executive forbidden.
    l2_mgr = client.get("/auth/test/manager", headers=_auth_headers(tokens["l2manager"]))
    assert l2_mgr.status_code == 200
    assert l2_mgr.json()["visible_user_count"] == 4
    assert client.get("/auth/test/executive", headers=_auth_headers(tokens["l2manager"])).status_code == 403

    # L1 Manager: /agent & /manager ok (sees self + l2 + 3 agents = 5), /executive forbidden.
    l1_mgr = client.get("/auth/test/manager", headers=_auth_headers(tokens["l1manager"]))
    assert l1_mgr.status_code == 200
    assert l1_mgr.json()["visible_user_count"] == 5
    assert client.get("/auth/test/executive", headers=_auth_headers(tokens["l1manager"])).status_code == 403

    # Executive: can call everything and sees all 6 users.
    for path in ("/auth/test/agent", "/auth/test/manager", "/auth/test/executive"):
        resp = client.get(path, headers=_auth_headers(tokens["exec"]))
        assert resp.status_code == 200
        assert resp.json()["visible_user_count"] == 6

    # Hierarchy helper ordering
    assert has_role_or_higher(UserRole.EXECUTIVE, UserRole.L1_MANAGER)
    assert has_role_or_higher(UserRole.L1_MANAGER, UserRole.L2_MANAGER)
    assert has_role_or_higher(UserRole.L2_MANAGER, UserRole.AGENT)
    assert not has_role_or_higher(UserRole.AGENT, UserRole.L2_MANAGER)

    # Cycle safety in get_visible_user_ids
    with db_session_factory() as session:
        l1 = session.query(User).filter_by(username="l1manager").one()
        l2 = session.query(User).filter_by(username="l2manager").one()
        l1.manager_id = l2.id
        session.commit()
        visible = get_visible_user_ids(session, l1)
        assert len(visible) == 5


def test_audit_chain_events_no_secrets_and_tamper_detection(
    client: TestClient,
    db_session_factory,
) -> None:
    """Audit logs record auth lifecycle, verify hash chain, and never store secrets."""
    wrong_pw = "SuperSecretWrongPass#99"
    for _ in range(5):
        _login(client, "agent1", wrong_pw)

    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        agent1.locked_until = utc_now() - timedelta(seconds=1)
        session.commit()

    ok_login = _login(client, "agent1", TEST_PASSWORD)
    token = ok_login.json()["access_token"]
    client.post("/auth/logout", headers=_auth_headers(token))

    with db_session_factory() as session:
        rows = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        actions = {row.action for row in rows}
        assert {"LOGIN_FAILED", "ACCOUNT_LOCKED", "LOGIN_SUCCESS", "LOGOUT"}.issubset(actions)

        valid, broken_id = verify_audit_chain(session)
        assert valid is True
        assert broken_id is None

        for row in rows:
            serialized = json.dumps(row.details or {})
            assert TEST_PASSWORD not in serialized
            assert wrong_pw not in serialized
            assert token not in serialized

        # Direct sanitize check for defense-in-depth redaction.
        sanitized = sanitize_details({"password": "abc", "nested": {"access_token": "xyz", "ok": 1}})
        assert sanitized == {"password": "[REDACTED]", "nested": {"access_token": "[REDACTED]", "ok": 1}}

        # Tampering with a row breaks verification.
        tampered = rows[0]
        tampered.details = {"reason": "tampered"}
        session.commit()
        valid_after, broken_id_after = verify_audit_chain(session)
        assert valid_after is False
        assert broken_id_after == tampered.id

        # Appending after a valid entry preserves prev_hash link.
        log_action(session, action="TEST_PING", entity_type="system", entity_id="0")
        session.commit()
        newest = session.query(AuditLog).order_by(AuditLog.id.desc()).first()
        assert newest is not None
        assert newest.prev_hash == rows[-1].hash
