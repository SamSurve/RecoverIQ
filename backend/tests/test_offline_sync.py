"""Module 5B tests: offline migration, idempotency, POST /sync/batch, privacy, and adversarial cases."""

from __future__ import annotations

import json
import sqlite3
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine, is_postgres_test_env  # noqa: E402
from app.core.database import create_engine_for_url, get_db, init_db  # noqa: E402
from app.core.security import create_access_token, revoke_token  # noqa: E402
from app.models.cases import Allocation, Case, RiskScore  # noqa: E402
from app.models.engagement import BorrowerNote, ContactAttempt, Dispute, Promise, Visit  # noqa: E402
from app.models.enums import (  # noqa: E402
    CaseStatus,
    ContactChannel,
    ContactStatus,
    DisputeStatus,
    NoteSource,
    PromiseStatus,
)
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.agent_actions import get_case_timeline  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.utils.offline import is_recorded_offline  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module5b-only"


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
    db_path = tmp_path / "test_module5b.db"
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


def _headers_for(
    db_session_factory,
    test_settings: Settings,
    username: str,
    *,
    expires_delta: timedelta | None = None,
    jti: str | None = None,
) -> dict[str, str]:
    with db_session_factory() as session:
        user = session.query(User).filter_by(username=username).one()
        token = create_access_token(
            user_id=user.id,
            role=user.role,
            settings=test_settings,
            expires_delta=expires_delta,
            jti=jti,
        )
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


@pytest.mark.skipif(is_postgres_test_env(), reason="Legacy SQLite ALTER TABLE upgrade test")
def test_idempotent_db_upgrade_adds_unique_client_action_id_and_preserves_rows(tmp_path: Path) -> None:
    """Upgrading a pre-5B SQLite DB keeps existing NULL rows and enforces UNIQUE client_action_id."""
    db_path = tmp_path / "legacy_pre_5b.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE visits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            agent_id INTEGER NOT NULL,
            checkin_time DATETIME NOT NULL,
            latitude FLOAT,
            longitude FLOAT,
            outcome VARCHAR(120) NOT NULL,
            notes TEXT
        );
        CREATE TABLE contact_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            channel VARCHAR(16) NOT NULL,
            status VARCHAR(32) NOT NULL,
            message TEXT,
            language VARCHAR(16),
            sent_at DATETIME NOT NULL
        );
        CREATE TABLE borrower_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            agent_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            language VARCHAR(16) NOT NULL,
            source VARCHAR(16) NOT NULL,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE promises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            promised_date DATE NOT NULL,
            promised_amount NUMERIC(14,2) NOT NULL,
            status VARCHAR(16) NOT NULL,
            created_by INTEGER NOT NULL
        );
        INSERT INTO visits (case_id, agent_id, checkin_time, outcome) VALUES (1, 1, '2026-12-01 00:00:00', 'Borrower met');
        INSERT INTO visits (case_id, agent_id, checkin_time, outcome) VALUES (1, 1, '2026-12-02 00:00:00', 'Premises locked');
        """
    )
    conn.commit()
    conn.close()

    engine = create_engine_for_url(f"sqlite:///{db_path.as_posix()}")
    try:
        init_db(engine)
        init_db(engine)  # Must be idempotent on repeated calls.

        inspector = inspect(engine)
        for table in ("visits", "contact_attempts", "borrower_notes", "promises"):
            cols = {col["name"] for col in inspector.get_columns(table)}
            assert "client_action_id" in cols
            assert "captured_at" in cols
            indexes = inspector.get_indexes(table)
            assert any(idx.get("unique") and idx.get("column_names") == ["client_action_id"] for idx in indexes)

        with Session(bind=engine) as session:
            # Both pre-existing NULL rows remain valid.
            rows = session.execute(
                Visit.__table__.select().where(Visit.client_action_id.is_(None))
            ).all()
            assert len(rows) == 2

        # Duplicate non-NULL UUID is blocked by SQLite unique index.
        raw = sqlite3.connect(db_path)
        dup_id = str(uuid.uuid4())
        raw.execute(
            "INSERT INTO visits (case_id, agent_id, checkin_time, outcome, client_action_id) VALUES (1, 1, '2026-12-03 00:00:00', 'Met', ?)",
            (dup_id,),
        )
        with pytest.raises(sqlite3.IntegrityError):
            raw.execute(
                "INSERT INTO visits (case_id, agent_id, checkin_time, outcome, client_action_id) VALUES (1, 1, '2026-12-03 00:00:00', 'Met', ?)",
                (dup_id,),
            )
        raw.close()
    finally:
        engine.dispose()


def test_sync_batch_applies_once_ignores_duplicates_and_audits_without_pii(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Applying the same batch twice creates zero duplicates, marks offline capture, and keeps audit PII-free."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")

    offline_ts = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    tomorrow = (date.today() + timedelta(days=2)).isoformat()
    visit_id = str(uuid.uuid4())
    call_id = str(uuid.uuid4())
    note_id = str(uuid.uuid4())
    promise_id = str(uuid.uuid4())
    secret_note_text = "Borrower Ramesh Patil 9876543210 said he will pay soon."

    batch_payload = {
        "actions": [
            {
                "client_action_id": visit_id,
                "type": "VISIT",
                "case_id": ramesh_id,
                "captured_at": offline_ts,
                "payload": {
                    "latitude": 18.5089,
                    "longitude": 73.8505,
                    "outcome": "Borrower met",
                    "notes": "Private doorstep note 9876543210",
                },
            },
            {
                "client_action_id": call_id,
                "type": "CALL",
                "case_id": ramesh_id,
                "captured_at": offline_ts,
                "payload": {
                    "outcome": "Spoke with borrower",
                    "notes": "Private call note ramesh.patil@demo.invalid",
                },
            },
            {
                "client_action_id": note_id,
                "type": "NOTE",
                "case_id": ramesh_id,
                "captured_at": offline_ts,
                "payload": {
                    "text": secret_note_text,
                    "language": "en",
                    "source": "TYPED",
                    "reason_code": "BUSINESS_SLOWDOWN",
                },
            },
            {
                "client_action_id": promise_id,
                "type": "PROMISE",
                "case_id": ramesh_id,
                "captured_at": offline_ts,
                "payload": {
                    "promised_date": tomorrow,
                    "promised_amount": "5000.00",
                    "note": "Private promise note DEMO-ACC-0001",
                },
            },
            # Duplicate inside the same batch with uppercase UUID.
            {
                "client_action_id": visit_id.upper(),
                "type": "VISIT",
                "case_id": ramesh_id,
                "captured_at": offline_ts,
                "payload": {
                    "latitude": 18.5089,
                    "longitude": 73.8505,
                    "outcome": "Borrower met",
                },
            },
        ]
    }

    first = client.post("/sync/batch", headers=agent1_headers, json=batch_payload)
    assert first.status_code == 200
    assert first.headers.get("cache-control") == "no-store"
    body1 = first.json()
    assert body1["total"] == 5
    assert body1["applied"] == 4
    assert body1["duplicate_ignored"] == 1
    assert body1["rejected"] == 0
    for item in body1["results"][:4]:
        assert item["status"] == "APPLIED"
        assert item["recorded_offline"] is True
        assert item["server_time"] is not None
        assert item["case_status"] != "PAID"
        assert item["case_status"] != "CLOSED"
    assert body1["results"][4]["status"] == "DUPLICATE_IGNORED"

    # Re-send identical batch: zero new rows created.
    second = client.post("/sync/batch", headers=agent1_headers, json=batch_payload)
    assert second.status_code == 200
    body2 = second.json()
    assert body2["applied"] == 0
    assert body2["duplicate_ignored"] == 5
    assert body2["rejected"] == 0

    with db_session_factory() as session:
        assert session.query(Visit).filter_by(case_id=ramesh_id).count() == 1
        assert (
            session.query(ContactAttempt)
            .filter_by(case_id=ramesh_id, channel=ContactChannel.CALL)
            .count()
            == 1
        )
        assert session.query(BorrowerNote).filter_by(case_id=ramesh_id).count() == 1
        assert session.query(Promise).filter_by(case_id=ramesh_id).count() == 1
        case = session.get(Case, ramesh_id)
        assert case is not None and case.status == CaseStatus.PROMISE_MADE

        # Hash chain must verify cleanly and contain ZERO PII or note text.
        valid, broken_id = verify_audit_chain(session)
        assert valid is True and broken_id is None

        sync_audits = session.query(AuditLog).filter_by(action="SYNC_BATCH_APPLIED").all()
        assert len(sync_audits) == 2
        assert sync_audits[0].details == {
            "total": 5,
            "applied": 4,
            "duplicate_ignored": 1,
            "rejected": 0,
            "applied_by_type": {"VISIT": 1, "CALL": 1, "NOTE": 1, "PROMISE": 1},
        }
        assert sync_audits[1].details == {
            "total": 5,
            "applied": 0,
            "duplicate_ignored": 5,
            "rejected": 0,
            "applied_by_type": {},
        }

        all_logs = session.query(AuditLog).all()
        for row in all_logs:
            blob = json.dumps(row.details or {})
            for sensitive in (
                "Ramesh Patil",
                "9876543210",
                "ramesh.patil@demo.invalid",
                "DEMO-ACC-0001",
                secret_note_text,
                "18.5089",
                "73.8505",
                "Private doorstep note",
                "Private call note",
                "Private promise note",
            ):
                assert sensitive not in blob


def test_partial_batch_other_agent_stale_promise_and_open_promise_conflicts(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """One bad action never fails the batch; wrong agent and invalid promises are REJECTED with reasons."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    agent2_headers = _headers_for(db_session_factory, test_settings, "agent2")
    _seed_routed_cases(client, exec_headers)

    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")  # agent1
    priya_id = _case_id(db_session_factory, "DEMO-ACC-0004")  # agent2

    yesterday_date = (date.today() - timedelta(days=1)).isoformat()
    yesterday_ts = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    future_valid_date = (date.today() + timedelta(days=2)).isoformat()
    shared_uuid = str(uuid.uuid4())

    batch = {
        "actions": [
            # Valid visit for agent1
            {
                "client_action_id": shared_uuid,
                "type": "VISIT",
                "case_id": ramesh_id,
                "captured_at": yesterday_ts,
                "payload": {"latitude": 18.51, "longitude": 73.85, "outcome": "Borrower met"},
            },
            # Wrong agent's case -> REJECTED
            {
                "client_action_id": str(uuid.uuid4()),
                "type": "CALL",
                "case_id": priya_id,
                "payload": {"outcome": "No answer"},
            },
            # Stale promise (date in past despite yesterday captured_at) -> REJECTED
            {
                "client_action_id": str(uuid.uuid4()),
                "type": "PROMISE",
                "case_id": ramesh_id,
                "captured_at": yesterday_ts,
                "payload": {"promised_date": yesterday_date, "promised_amount": "1000.00"},
            },
            # Valid promise -> APPLIED
            {
                "client_action_id": str(uuid.uuid4()),
                "type": "PROMISE",
                "case_id": ramesh_id,
                "payload": {"promised_date": future_valid_date, "promised_amount": "1000.00"},
            },
            # Second promise while OPEN promise exists -> REJECTED
            {
                "client_action_id": str(uuid.uuid4()),
                "type": "PROMISE",
                "case_id": ramesh_id,
                "payload": {"promised_date": future_valid_date, "promised_amount": "500.00"},
            },
            # Forbidden offline payment action -> REJECTED
            {
                "client_action_id": str(uuid.uuid4()),
                "type": "PAYMENT",
                "case_id": ramesh_id,
                "payload": {"amount": "1000.00", "status": "PAID"},
            },
            # Valid call with sneaky extra status field -> REJECTED
            {
                "client_action_id": str(uuid.uuid4()),
                "type": "CALL",
                "case_id": ramesh_id,
                "payload": {"outcome": "No answer", "case_status": "CLOSED"},
            },
            # Valid call at the end -> still APPLIED despite earlier failures!
            {
                "client_action_id": str(uuid.uuid4()),
                "type": "CALL",
                "case_id": ramesh_id,
                "payload": {"outcome": "Callback requested"},
            },
        ]
    }

    resp = client.post("/sync/batch", headers=agent1_headers, json=batch)
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert resp.json()["applied"] == 3
    assert resp.json()["rejected"] == 5

    assert results[0]["status"] == "APPLIED"
    assert results[1]["status"] == "REJECTED"
    assert "assigned to you" in (results[1]["reason"] or "").lower()
    assert results[2]["status"] == "REJECTED"
    assert "today" in (results[2]["reason"] or "").lower()
    assert results[3]["status"] == "APPLIED"
    assert results[4]["status"] == "REJECTED"
    assert "open promise" in (results[4]["reason"] or "").lower()
    assert results[5]["status"] == "REJECTED"
    assert "not allowed offline" in (results[5]["reason"] or "").lower()
    assert results[6]["status"] == "REJECTED"
    assert "unexpected fields" in (results[6]["reason"] or "").lower()
    assert results[7]["status"] == "APPLIED"

    # Cross-agent UUID probe: agent2 submitting agent1's client_action_id on Priya's case must be REJECTED (no leak).
    probe = client.post(
        "/sync/batch",
        headers=agent2_headers,
        json={
            "actions": [
                {
                    "client_action_id": shared_uuid,
                    "type": "VISIT",
                    "case_id": priya_id,
                    "payload": {"latitude": 18.5, "longitude": 73.8, "outcome": "Borrower met"},
                }
            ]
        },
    )
    assert probe.status_code == 200
    probe_item = probe.json()["results"][0]
    assert probe_item["status"] == "REJECTED"
    assert probe_item["entity_id"] is None
    assert "already used" in (probe_item["reason"] or "").lower()


def test_online_endpoints_share_client_action_id_with_sync_batch(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Online visit/call/note/promise endpoints support idempotent replay and interoperate with /sync/batch."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")

    visit_uuid = str(uuid.uuid4())
    call_uuid = str(uuid.uuid4())
    note_uuid = str(uuid.uuid4())
    promise_uuid = str(uuid.uuid4())
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    v1 = client.post(
        f"/cases/{ramesh_id}/visits",
        headers=agent1_headers,
        json={
            "latitude": 18.51,
            "longitude": 73.85,
            "outcome": "Borrower met",
            "client_action_id": visit_uuid,
        },
    )
    assert v1.status_code == 200 and v1.json()["duplicate"] is False
    v2 = client.post(
        f"/cases/{ramesh_id}/visits",
        headers=agent1_headers,
        json={
            "latitude": 18.51,
            "longitude": 73.85,
            "outcome": "Borrower met",
            "client_action_id": visit_uuid.upper(),
        },
    )
    assert v2.status_code == 200 and v2.json()["duplicate"] is True
    assert v2.json()["id"] == v1.json()["id"]

    c1 = client.post(
        f"/cases/{ramesh_id}/calls",
        headers=agent1_headers,
        json={"outcome": "No answer", "client_action_id": call_uuid},
    )
    assert c1.status_code == 200 and c1.json()["duplicate"] is False
    c2 = client.post(
        f"/cases/{ramesh_id}/calls",
        headers=agent1_headers,
        json={"outcome": "No answer", "client_action_id": call_uuid},
    )
    assert c2.status_code == 200 and c2.json()["duplicate"] is True

    n1 = client.post(
        f"/cases/{ramesh_id}/notes",
        headers=agent1_headers,
        json={
            "text": "Will pay after salary.",
            "language": "en",
            "source": "TYPED",
            "client_action_id": note_uuid,
        },
    )
    assert n1.status_code == 201 and n1.json()["duplicate"] is False
    n2 = client.post(
        f"/cases/{ramesh_id}/notes",
        headers=agent1_headers,
        json={
            "text": "Will pay after salary.",
            "language": "en",
            "source": "TYPED",
            "client_action_id": note_uuid,
        },
    )
    assert n2.status_code == 200 and n2.json()["duplicate"] is True
    assert n2.json()["id"] == n1.json()["id"]

    p1 = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={
            "promised_date": tomorrow,
            "promised_amount": "2500.00",
            "client_action_id": promise_uuid,
        },
    )
    assert p1.status_code == 200 and p1.json()["duplicate"] is False
    p2 = client.post(
        f"/cases/{ramesh_id}/promises",
        headers=agent1_headers,
        json={
            "promised_date": tomorrow,
            "promised_amount": "2500.00",
            "client_action_id": promise_uuid,
        },
    )
    assert p2.status_code == 200 and p2.json()["duplicate"] is True
    assert p2.json()["id"] == p1.json()["id"]

    # Replaying the same UUIDs via /sync/batch reports DUPLICATE_IGNORED.
    sync_replay = client.post(
        "/sync/batch",
        headers=agent1_headers,
        json={
            "actions": [
                {
                    "client_action_id": visit_uuid,
                    "type": "VISIT",
                    "case_id": ramesh_id,
                    "payload": {"latitude": 18.51, "longitude": 73.85, "outcome": "Borrower met"},
                },
                {
                    "client_action_id": promise_uuid,
                    "type": "PROMISE",
                    "case_id": ramesh_id,
                    "payload": {"promised_date": tomorrow, "promised_amount": "2500.00"},
                },
            ]
        },
    )
    assert sync_replay.status_code == 200
    assert sync_replay.json()["duplicate_ignored"] == 2
    assert sync_replay.json()["applied"] == 0


def test_adversarial_roles_tokens_malformed_and_huge_payloads(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Adversarial matrix: wrong role, expired/revoked token, malformed inputs, >50 batch, >256KB body."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l1_headers = _headers_for(db_session_factory, test_settings, "l1manager")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
    _seed_routed_cases(client, exec_headers)
    ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")

    # Wrong roles -> 403.
    for headers in (l2_headers, l1_headers, exec_headers):
        assert client.post("/sync/batch", headers=headers, json={"actions": []}).status_code == 403

    # Missing, expired, and revoked tokens -> 401.
    assert client.post("/sync/batch", json={"actions": []}).status_code == 401
    expired_headers = _headers_for(
        db_session_factory,
        test_settings,
        "agent1",
        expires_delta=timedelta(minutes=-5),
    )
    assert client.post("/sync/batch", headers=expired_headers, json={"actions": []}).status_code == 401

    revoked_jti = uuid.uuid4().hex
    revoked_headers = _headers_for(db_session_factory, test_settings, "agent1", jti=revoked_jti)
    with db_session_factory() as session:
        revoke_token(session, jti=revoked_jti, expires_at=datetime.now(timezone.utc) + timedelta(minutes=15))
        session.commit()
    assert client.post("/sync/batch", headers=revoked_headers, json={"actions": []}).status_code == 401

    # Malformed envelopes -> 400 / 422.
    assert (
        client.post(
            "/sync/batch",
            headers={**agent1_headers, "Content-Type": "application/json"},
            content=b"{not-json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/sync/batch",
            headers={**agent1_headers, "Content-Type": "application/json"},
            content=b"\xff\xfe",
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/sync/batch",
            headers={**agent1_headers, "Content-Type": "application/json"},
            content=b'{"actions":[{"client_action_id":"bad","type":"VISIT","case_id":1,"payload":{"latitude":NaN}}]}',
        ).status_code
        == 400
    )
    assert client.post("/sync/batch", headers=agent1_headers, json=[]).status_code == 422
    assert client.post("/sync/batch", headers=agent1_headers, json={"actions": [], "extra": 1}).status_code == 422
    assert client.post("/sync/batch", headers=agent1_headers, json={"actions": [{}] * 51}).status_code == 422

    # Invalid per-item shapes are REJECTED individually without failing the request.
    malformed_batch = client.post(
        "/sync/batch",
        headers=agent1_headers,
        json={
            "actions": [
                "not-an-object",
                {"client_action_id": "not-a-uuid", "type": "VISIT", "case_id": ramesh_id, "payload": {}},
                {"client_action_id": str(uuid.uuid4()), "type": "VISIT", "case_id": True, "payload": {}},
                {"client_action_id": str(uuid.uuid4()), "type": "VISIT", "case_id": str(ramesh_id), "payload": {}},
                {
                    "client_action_id": str(uuid.uuid4()),
                    "type": "VISIT",
                    "case_id": ramesh_id,
                    "captured_at": "yesterday-ish",
                    "payload": {},
                },
                {
                    "client_action_id": str(uuid.uuid4()),
                    "type": "NOTE",
                    "case_id": ramesh_id,
                    "payload": {"text": "x" * 2500, "language": "en", "source": "TYPED"},
                },
            ]
        },
    )
    assert malformed_batch.status_code == 200
    assert malformed_batch.json()["rejected"] == 6
    assert malformed_batch.json()["applied"] == 0
    # Ensure huge input text is NOT echoed back in rejection reason.
    assert "x" * 200 not in json.dumps(malformed_batch.json())

    # Huge payload (> 256 KB) -> 413.
    huge_text = "a" * (270 * 1024)
    huge_resp = client.post(
        "/sync/batch",
        headers=agent1_headers,
        json={
            "actions": [
                {
                    "client_action_id": str(uuid.uuid4()),
                    "type": "NOTE",
                    "case_id": ramesh_id,
                    "payload": {"text": huge_text, "language": "en", "source": "TYPED"},
                }
            ]
        },
    )
    assert huge_resp.status_code == 413

    # Future device timestamp does NOT trigger recorded_offline and does NOT replace server UTC.
    future_ts = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    assert is_recorded_offline(datetime.fromisoformat(future_ts), datetime.now(timezone.utc)) is False


def test_concurrent_duplicate_submissions_persist_once(
    db_session_factory,
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simultaneous duplicate sync submissions persist exactly one row with zero errors."""
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    def _override_get_db():
        with db_session_factory() as session:
            yield session

    app_main.app.dependency_overrides[get_db] = _override_get_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        exec_headers = _headers_for(db_session_factory, test_settings, "exec")
        agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")
        with TestClient(app_main.app) as setup_client:
            _seed_routed_cases(setup_client, exec_headers)
        ramesh_id = _case_id(db_session_factory, "DEMO-ACC-0001")
        dup_uuid = str(uuid.uuid4())
        payload = {
            "actions": [
                {
                    "client_action_id": dup_uuid,
                    "type": "VISIT",
                    "case_id": ramesh_id,
                    "payload": {
                        "latitude": 18.5089,
                        "longitude": 73.8505,
                        "outcome": "Borrower met",
                    },
                }
            ]
        }

        def _send(_i: int):
            with TestClient(app_main.app) as c:
                return c.post("/sync/batch", headers=agent1_headers, json=payload)

        with ThreadPoolExecutor(max_workers=5) as pool:
            responses = list(pool.map(_send, range(5)))

        assert all(r.status_code == 200 for r in responses)
        statuses = [r.json()["results"][0]["status"] for r in responses]
        assert statuses.count("APPLIED") == 1
        assert statuses.count("DUPLICATE_IGNORED") == 4

        with db_session_factory() as session:
            assert session.query(Visit).filter_by(client_action_id=dup_uuid).count() == 1
    finally:
        app_main.app.dependency_overrides.clear()


def test_timeline_same_tick_secondary_ordering_is_deterministic(
    db_session_factory,
) -> None:
    """When SCORE, ALLOCATION, VISIT, CALL, PROMISE, DISPUTE share identical timestamps, order is stable."""
    with db_session_factory() as session:
        agent = session.query(User).filter_by(username="agent1").one()
        from app.models.users import Borrower

        borrower = Borrower(
            full_name="Tie Break",
            phone="9800000111",
            city="Pune",
            state="Maharashtra",
            pin_code="411030",
            preferred_language="en",
        )
        session.add(borrower)
        session.flush()
        account = LoanAccount(
            account_number="TIE-ACC-1",
            borrower_id=borrower.id,
            loan_amount=Decimal("10000.00"),
            emi_amount=Decimal("2000.00"),
            overdue_amount=Decimal("4000.00"),
            missed_emis=2,
            dpd=45,
            broken_promises=0,
        )
        session.add(account)
        session.flush()
        same_ts = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
        case = Case(
            account_id=account.id,
            status=CaseStatus.IN_PROGRESS,
            risk_score=70,
            assigned_agent_id=agent.id,
            created_at=same_ts,
            updated_at=same_ts,
        )
        session.add(case)
        session.flush()

        # Insert in reverse alphabetical/priority order on the exact same timestamp.
        session.add(
            Dispute(
                case_id=case.id,
                reason_code="OTHER",
                reason="Test dispute",
                status=DisputeStatus.OPEN,
                created_by=agent.id,
                created_at=same_ts,
            )
        )
        session.add(
            Promise(
                case_id=case.id,
                promised_date=date(2026, 12, 25),
                promised_amount=Decimal("1000.00"),
                status=PromiseStatus.OPEN,
                created_by=agent.id,
                created_at=same_ts,
            )
        )
        session.add(
            ContactAttempt(
                case_id=case.id,
                channel=ContactChannel.CALL,
                status=ContactStatus.SENT,
                message="No answer",
                sent_at=same_ts,
            )
        )
        session.add(
            Visit(
                case_id=case.id,
                agent_id=agent.id,
                checkin_time=same_ts,
                latitude=18.5,
                longitude=73.8,
                outcome="Borrower met",
            )
        )
        session.add(
            Allocation(
                case_id=case.id,
                agent_id=agent.id,
                allocated_by=agent.id,
                reason="Auto",
                created_at=same_ts,
            )
        )
        session.add(
            RiskScore(
                case_id=case.id,
                score=70,
                reasons=["Test reason"],
                model_version="rules-v1",
                created_at=same_ts,
            )
        )
        session.commit()

        items = get_case_timeline(session, case_id=case.id)
        assert [item["event_type"] for item in items] == [
            "SCORE",
            "ALLOCATION",
            "VISIT",
            "CALL",
            "PROMISE",
            "DISPUTE",
        ]
