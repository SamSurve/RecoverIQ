"""Tests for Module 9A read-only audit trail API, hash-chain verification, and CSV export."""

from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine  # noqa: E402
from app.core.database import get_db, init_db  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.users import User  # noqa: E402
from app.services.audit import log_action  # noqa: E402

TEST_SECRET = "test-secret-key-for-recoveriq-audit-trail"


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
        environment="test",
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_audit_trail.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as session:
        exec_u = User(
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
        session.add_all([exec_u, l1])
        session.flush()
        l2_a = User(
            username="l2a",
            password_hash=hash_password("Pass123!"),
            full_name="L2 Team A",
            role=UserRole.L2_MANAGER,
            manager_id=l1.id,
        )
        l2_b = User(
            username="l2b",
            password_hash=hash_password("Pass123!"),
            full_name="L2 Team B",
            role=UserRole.L2_MANAGER,
        )
        session.add_all([l2_a, l2_b])
        session.flush()
        a1 = User(
            username="agent1",
            password_hash=hash_password("Pass123!"),
            full_name="Agent One",
            role=UserRole.AGENT,
            manager_id=l2_a.id,
            pin_codes=["411030"],
        )
        a_other = User(
            username="agent_other",
            password_hash=hash_password("Pass123!"),
            full_name="Agent Other",
            role=UserRole.AGENT,
            manager_id=l2_b.id,
            pin_codes=["400001"],
        )
        session.add_all([a1, a_other])
        session.flush()

        log_action(
            session,
            action="VISIT_CHECKIN",
            entity_type="CASE",
            entity_id="1",
            actor_id=a1.id,
            actor_role=a1.role.value,
            details={"case_id": 1, "outcome": "MET_BORROWER"},
        )
        log_action(
            session,
            action="CONTACT_REVEALED",
            entity_type="CASE",
            entity_id="1",
            actor_id=a1.id,
            actor_role=a1.role.value,
            details={"case_id": 1, "reason": "CALL_BORROWER"},
        )
        log_action(
            session,
            action="CALL_LOGGED",
            entity_type="CASE",
            entity_id="2",
            actor_id=a_other.id,
            actor_role=a_other.role.value,
            details={"case_id": 2, "outcome": "NO_ANSWER"},
        )
        session.commit()
    try:
        yield SessionLocal, engine
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_session_factory, test_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    SessionLocal, _engine = db_session_factory

    def _override_get_db():
        db = SessionLocal()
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


def _headers(SessionLocal, settings: Settings, username: str) -> dict[str, str]:
    with SessionLocal() as session:
        user = session.query(User).filter_by(username=username).one()
        token = create_access_token(user_id=user.id, role=user.role, settings=settings)
    return {"Authorization": f"Bearer {token}"}


def test_audit_scoping_filters_export_and_readonly(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    SessionLocal, _engine = db_session_factory
    exec_h = _headers(SessionLocal, test_settings, "exec")
    l1_h = _headers(SessionLocal, test_settings, "l1manager")
    l2_h = _headers(SessionLocal, test_settings, "l2a")
    agent_h = _headers(SessionLocal, test_settings, "agent1")

    # Agents get 403 on all audit endpoints.
    assert client.get("/audit", headers=agent_h).status_code == 403
    assert client.get("/audit/verify", headers=agent_h).status_code == 403
    assert client.get("/audit/export.csv", headers=agent_h).status_code == 403

    # L2 Manager sees only Team A events (2 rows), cannot verify or export.
    l2_res = client.get("/audit", headers=l2_h)
    assert l2_res.status_code == 200
    assert l2_res.json()["total"] == 2
    assert [row["action"] for row in l2_res.json()["items"]] == ["CONTACT_REVEALED", "VISIT_CHECKIN"]
    assert client.get("/audit/verify", headers=l2_h).status_code == 403
    assert client.get("/audit/export.csv", headers=l2_h).status_code == 403

    # Executive sees all 3 rows, newest first.
    exec_res = client.get("/audit", headers=exec_h)
    assert exec_res.status_code == 200
    assert exec_res.json()["total"] == 3

    # Filters work cleanly.
    today_str = datetime.now(timezone.utc).date().isoformat()
    filtered = client.get(
        f"/audit?action=CONTACT_REVEALED&entity_type=CASE&entity_id=1&actor=agent1&date_from={today_str}",
        headers=l1_h,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["action"] == "CONTACT_REVEALED"

    # CSV export works for L1/EXEC and contains no personal data.
    csv_res = client.get("/audit/export.csv", headers=l1_h)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "CONTACT_REVEALED" in csv_res.text
    assert "9876543210" not in csv_res.text

    # No write/edit/delete endpoints exist for audit.
    assert client.post("/audit", headers=exec_h, json={}).status_code == 405
    assert client.put("/audit/1", headers=exec_h, json={}).status_code in (404, 405)
    assert client.delete("/audit/1", headers=exec_h).status_code in (404, 405)


def test_audit_verify_clean_and_tampered_chain(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    SessionLocal, engine = db_session_factory
    l1_h = _headers(SessionLocal, test_settings, "l1manager")

    clean = client.get("/audit/verify", headers=l1_h)
    assert clean.status_code == 200
    assert clean.json()["ok"] is True
    assert clean.json()["total_rows_checked"] == 3
    assert clean.json()["first_broken_row_id"] is None

    # Tamper with row 2 directly in the test DB and verify detection.
    with engine.begin() as conn:
        conn.execute(text("UPDATE audit_logs SET action = 'TAMPERED' WHERE id = 2"))

    tampered = client.get("/audit/verify", headers=l1_h)
    assert tampered.status_code == 200
    assert tampered.json()["ok"] is False
    assert tampered.json()["total_rows_checked"] == 3
    assert tampered.json()["first_broken_row_id"] == 2


def test_audit_csv_export_neutralises_formula_cells(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Audit CSV export prefixes cells starting with =, +, -, or @ with a single quote."""
    import csv
    import io

    from app.routers.audit import _csv_safe

    assert _csv_safe("=1+1") == "'=1+1"
    assert _csv_safe("+cmd") == "'+cmd"
    assert _csv_safe("-100") == "'-100"
    assert _csv_safe("@SUM(A1)") == "'@SUM(A1)"
    assert _csv_safe("NORMAL") == "NORMAL"
    assert _csv_safe(None) == ""

    SessionLocal, _engine = db_session_factory
    with SessionLocal() as session:
        exec_u = session.query(User).filter_by(username="exec").one()
        for idx, val in enumerate(("=SUM(A1:A2)", "+1+2", "-500", "@evil"), start=1):
            log_action(
                session,
                action=f"{val}_ACTION",
                entity_type="CASE",
                entity_id=f"{val}-{idx}",
                actor_id=exec_u.id,
                actor_role=exec_u.role.value,
                details={"note": val},
            )
        session.commit()

    exec_h = _headers(SessionLocal, test_settings, "exec")
    res = client.get("/audit/export.csv", headers=exec_h)
    assert res.status_code == 200
    rows = list(csv.DictReader(io.StringIO(res.text)))
    actions = {r["action"] for r in rows}
    entity_ids = {r["entity_id"] for r in rows}
    assert "'=SUM(A1:A2)_ACTION" in actions
    assert "'+1+2_ACTION" in actions
    assert "'-500_ACTION" in actions
    assert "'@evil_ACTION" in actions
    assert "'=SUM(A1:A2)-1" in entity_ids
    assert "'+1+2-2" in entity_ids
    assert "'-500-3" in entity_ids
    assert "'@evil-4" in entity_ids

