"""Tests for Module 10 borrower notes, encryption at rest, sentiment lexicon, overrides, and privacy view."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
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
from app.core.encryption import ENC_PREFIX  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.engagement import BorrowerNote, Promise  # noqa: E402
from app.models.enums import CaseChannel, CaseStatus, NoteSentiment, NoteSource, UserRole  # noqa: E402
from app.models.governance import AuditLog, ConfigSetting  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.sentiment import score_text_sentiment  # noqa: E402
from seed.demo_notes import cleanup_demo_notes, seed_demo_notes  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module10-notes"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-module10"

# At least 6 examples per language covering positive, negative, neutral, negated, and mixed.
LEXICON_TEST_TABLE: list[tuple[str, str, str, str]] = [
    # English (7)
    ("en", "positive", "Will pay tomorrow morning", "POSITIVE"),
    ("en", "positive", "No problem, I will transfer today", "POSITIVE"),
    ("en", "negative", "Lost job and facing medical emergency", "NEGATIVE"),
    ("en", "negative", "I cannot pay this month", "NEGATIVE"),
    ("en", "neutral", "Asked to call back on Friday", "NEUTRAL"),
    ("en", "negated", "Will not pay until invoice clears", "NEGATIVE"),
    ("en", "mixed", "Salary delayed but I will pay next week", "NEUTRAL"),
    # Hindi — Devanagari and Roman (8)
    ("hi", "positive", "पैसे कल दे दूँगा", "POSITIVE"),
    ("hi", "positive", "कोई समस्या नहीं, जमा कर दूंगा", "POSITIVE"),
    ("hi", "negative", "नौकरी चली गई, अस्पताल में हैं", "NEGATIVE"),
    ("hi", "neutral", "कल दोपहर को बात करेंगे", "NEUTRAL"),
    ("hi", "negated", "पैसे नहीं दूँगा", "NEGATIVE"),
    ("hi", "mixed", "बीमार हूँ लेकिन शुक्रवार को भुगतान करूँगा", "NEUTRAL"),
    ("hi", "roman_positive", "pay karunga", "POSITIVE"),
    ("hi", "roman_negated", "nahi dunga", "NEGATIVE"),
    # Marathi — Devanagari and Roman (8)
    ("mr", "positive", "पैसे शुक्रवारी नक्की देईन", "POSITIVE"),
    ("mr", "positive", "काही अडचण नाही, वेळेवर देईन", "POSITIVE"),
    ("mr", "negative", "नोकरी गेली, दवाखान्यात खर्च आहे", "NEGATIVE"),
    ("mr", "neutral", "उद्या दुपारी फोन करा", "NEUTRAL"),
    ("mr", "negated", "पैसे देणार नाही", "NEGATIVE"),
    ("mr", "mixed", "आजारपण आहे पण पुढच्या आठवड्यात पैसे भरेन", "NEUTRAL"),
    ("mr", "roman_positive", "nakki pay karin", "POSITIVE"),
    ("mr", "roman_negated", "paise denar nahi", "NEGATIVE"),
]


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
        environment="test",
    )


@pytest.fixture()
def db_env(tmp_path: Path):
    db_file = tmp_path / "test_module10_notes.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        exec_u = User(username="exec", password_hash=hash_password("Pass123!"), full_name="Exec User", role=UserRole.EXECUTIVE)
        l1 = User(username="l1manager", password_hash=hash_password("Pass123!"), full_name="L1 Mgr", role=UserRole.L1_MANAGER)
        session.add_all([exec_u, l1])
        session.flush()
        l2_a = User(username="l2_a", password_hash=hash_password("Pass123!"), full_name="L2 Team A", role=UserRole.L2_MANAGER, manager_id=l1.id)
        l2_b = User(username="l2_b", password_hash=hash_password("Pass123!"), full_name="L2 Team B", role=UserRole.L2_MANAGER, manager_id=l1.id)
        session.add_all([l2_a, l2_b])
        session.flush()
        a1 = User(username="agent1", password_hash=hash_password("Pass123!"), full_name="Agent One", role=UserRole.AGENT, manager_id=l2_a.id, pin_codes=["411030", "411001"])
        a2 = User(username="agent2", password_hash=hash_password("Pass123!"), full_name="Agent Two", role=UserRole.AGENT, manager_id=l2_b.id, pin_codes=["422001"])
        a3 = User(username="agent3", password_hash=hash_password("Pass123!"), full_name="Agent Three", role=UserRole.AGENT, manager_id=l2_a.id, pin_codes=["400001", "400050", "400068", "440001", "440010"])
        session.add_all([a1, a2, a3])
        session.commit()
    try:
        yield engine, factory
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_env, test_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    _engine, factory = db_env

    def _override_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(app_main, "init_db", lambda: None)
    app_main.app.dependency_overrides[get_db] = _override_db
    app_main.app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        with TestClient(app_main.app) as c:
            yield c
    finally:
        app_main.app.dependency_overrides.clear()


def _auth(factory, settings: Settings, username: str) -> dict[str, str]:
    with factory() as session:
        user = session.query(User).filter_by(username=username).one()
        tok = create_access_token(user_id=user.id, role=user.role, settings=settings)
    return {"Authorization": f"Bearer {tok}"}


def _seed_sample_cases(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post(
        "/cases/intake?auto_route=true",
        headers=headers,
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )
    assert resp.status_code == 200


def _case_id(factory, account_number: str) -> int:
    with factory() as session:
        case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == account_number)
            .one()
        )
        return case.id


@pytest.mark.parametrize("language,kind,sample_text,expected_label", LEXICON_TEST_TABLE)
def test_sentiment_lexicon_table(language: str, kind: str, sample_text: str, expected_label: str) -> None:
    """Verify starter lexicon rule-based scoring on >= 6 cases each for en, hi, and mr."""
    result = score_text_sentiment(sample_text, language=language)
    assert result["label"].value == expected_label, (
        f"[{language}/{kind}] {sample_text!r} -> got {result['label'].value} "
        f"(score={result['score']}, matches={result['matches']})"
    )
    assert -1.0 <= result["score"] <= 1.0


def test_note_capture_encryption_permissions_audit_and_no_auto_promise(
    client: TestClient,
    db_env,
    test_settings: Settings,
) -> None:
    """Notes enforce ownership, encrypt text at rest, omit text from audit, and never auto-create promises."""
    engine, factory = db_env
    exec_h = _auth(factory, test_settings, "exec")
    l2a_h = _auth(factory, test_settings, "l2_a")
    l2b_h = _auth(factory, test_settings, "l2_b")
    a1_h = _auth(factory, test_settings, "agent1")
    a2_h = _auth(factory, test_settings, "agent2")

    _seed_sample_cases(client, exec_h)
    ramesh_id = _case_id(factory, "DEMO-ACC-0001")  # assigned to agent1 under l2_a
    secret_note = "पुढच्या शुक्रवारी पैसे नक्की देईन, पण सध्या दवाखान्याचा खर्च आहे"
    promised_str = (date.today() + timedelta(days=5)).isoformat()

    # Invalid reason code and unsupported language are rejected.
    bad_reason = client.post(
        f"/cases/{ramesh_id}/notes",
        headers=a1_h,
        json={"text": "test", "language": "mr", "source": "TYPED", "reason_code": "INVALID_CODE"},
    )
    assert bad_reason.status_code == 422

    bad_lang = client.post(
        f"/cases/{ramesh_id}/notes",
        headers=a1_h,
        json={"text": "test", "language": "xx", "source": "TYPED"},
    )
    assert bad_lang.status_code == 422

    # Non-owner agent and managers cannot POST notes.
    assert client.post(f"/cases/{ramesh_id}/notes", headers=a2_h, json={"text": "x", "language": "en", "source": "TYPED"}).status_code == 403
    assert client.post(f"/cases/{ramesh_id}/notes", headers=l2a_h, json={"text": "x", "language": "en", "source": "TYPED"}).status_code == 403

    # Owner agent captures Marathi VOICE note verbatim.
    created = client.post(
        f"/cases/{ramesh_id}/notes",
        headers=a1_h,
        json={
            "text": secret_note,
            "language": "mr",
            "source": "VOICE",
            "reason_code": "MEDICAL",
            "stated_promise_date": promised_str,
        },
    )
    assert created.status_code == 201
    assert created.headers.get("cache-control") == "no-store"
    body = created.json()
    note_id = body["id"]
    assert body["text"] == secret_note
    assert body["language"] == "mr"
    assert body["source"] == "VOICE"
    assert body["reason_code"] == "MEDICAL"
    assert body["stated_promise_date"] == promised_str
    assert body["sentiment"] in ("POSITIVE", "NEUTRAL", "NEGATIVE")
    assert isinstance(body["sentiment_matches"], list)

    # Raw SQL shows ciphertext (never plaintext).
    with engine.connect() as conn:
        raw_text = conn.execute(
            text("SELECT text FROM borrower_notes WHERE id = :id"), {"id": note_id}
        ).scalar_one()
    assert raw_text.startswith(ENC_PREFIX)
    assert "दवाखान्याचा" not in raw_text
    assert secret_note not in raw_text

    # Audit entry MUST NOT contain note text or matched keywords, and hash chain verifies.
    with factory() as session:
        ok, bad_id = verify_audit_chain(session)
        assert ok is True, f"Broken audit chain at {bad_id}"
        audit_row = session.query(AuditLog).filter_by(action="NOTE_CAPTURED").one()
        blob = json.dumps(audit_row.details, ensure_ascii=False)
        assert secret_note not in blob
        assert "पैसे" not in blob
        assert "दवाखान्याचा" not in blob
        assert audit_row.details["language"] == "mr"
        assert audit_row.details["source"] == "VOICE"
        assert audit_row.details["note_id"] == note_id
        assert audit_row.details["case_id"] == ramesh_id
        # Must NOT create a promise or mark PAID/CLOSED.
        assert session.query(Promise).filter_by(case_id=ramesh_id).count() == 0
        case_row = session.get(Case, ramesh_id)
        assert case_row is not None and case_row.status not in (CaseStatus.PAID, CaseStatus.CLOSED)

    # GET permissions: owner agent, l2_a, exec allowed; other agent (a2) and other team manager (l2_b) get 403.
    assert client.get(f"/cases/{ramesh_id}/notes", headers=a1_h).status_code == 200
    assert client.get(f"/cases/{ramesh_id}/notes", headers=l2a_h).status_code == 200
    assert client.get(f"/cases/{ramesh_id}/notes", headers=exec_h).status_code == 200
    assert client.get(f"/cases/{ramesh_id}/notes", headers=a2_h).status_code == 403
    assert client.get(f"/cases/{ramesh_id}/notes", headers=l2b_h).status_code == 403

    # Manager sentiment override: agents -> 403, out-of-scope l2_b -> 403, in-scope l2_a -> 200.
    assert client.post(
        f"/notes/{note_id}/sentiment-override",
        headers=a1_h,
        json={"sentiment": "NEGATIVE", "reason": "Manual test"},
    ).status_code == 403
    assert client.post(
        f"/notes/{note_id}/sentiment-override",
        headers=l2b_h,
        json={"sentiment": "NEGATIVE", "reason": "Out of scope"},
    ).status_code == 403

    original_label = body["sentiment"]
    target_label = "NEGATIVE" if original_label != "NEGATIVE" else "POSITIVE"
    override_resp = client.post(
        f"/notes/{note_id}/sentiment-override",
        headers=l2a_h,
        json={"sentiment": target_label, "reason": "Borrower stressed medical expense on call"},
    )
    assert override_resp.status_code == 200
    ov = override_resp.json()
    assert ov["sentiment"] == target_label
    assert ov["sentiment_original"] == original_label
    assert ov["sentiment_override_reason"] == "Borrower stressed medical expense on call"

    with factory() as session:
        ok, _ = verify_audit_chain(session)
        assert ok is True
        ov_audit = session.query(AuditLog).filter_by(action="NOTE_SENTIMENT_OVERRIDDEN").one()
        ov_blob = json.dumps(ov_audit.details, ensure_ascii=False)
        assert secret_note not in ov_blob
        assert ov_audit.details["original_sentiment"] == original_label
        assert ov_audit.details["new_sentiment"] == target_label


def test_sentiment_dashboard_privacy_minimum_scoping_and_pin_lookup(
    client: TestClient,
    db_env,
    test_settings: Settings,
) -> None:
    """/dashboard/sentiment enforces RBAC, scoping, pin-code geo lookup, and hides small groups."""
    _engine, factory = db_env
    exec_h = _auth(factory, test_settings, "exec")
    l2a_h = _auth(factory, test_settings, "l2_a")
    a1_h = _auth(factory, test_settings, "agent1")

    _seed_sample_cases(client, exec_h)

    # Agents get 403.
    assert client.get("/dashboard/sentiment?level=state", headers=a1_h).status_code == 403

    # Corrupt borrower.city/state free text on Ramesh to confirm sentiment view uses pincode_coords.csv ONLY.
    with factory() as session:
        ramesh_case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0001")
            .one()
        )
        ramesh_case.account.borrower.city = "FAKE_FREE_TEXT_CITY"
        ramesh_case.account.borrower.state = "FAKE_FREE_TEXT_STATE"
        session.commit()

        # Seed demo notes (idempotent check too!)
        first_seed = seed_demo_notes(session)
        second_seed = seed_demo_notes(session)
        assert first_seed["notes_created"] >= 15
        assert second_seed["notes_created"] == 0
        assert second_seed["demo_accounts_created"] == 0

    # State view as exec: Maharashtra & Karnataka visible (>=3); Gujarat suppressed (2 < 3).
    state_resp = client.get("/dashboard/sentiment?level=state", headers=exec_h)
    assert state_resp.status_code == 200
    state_data = state_resp.json()
    assert state_data["min_notes"] == 3
    assert "mood_rule" in state_data
    by_state = {g["label"]: g for g in state_data["groups"]}
    assert "FAKE_FREE_TEXT_STATE" not in by_state
    assert by_state["Maharashtra"]["suppressed"] is False
    assert by_state["Maharashtra"]["note_count"] >= 3
    assert by_state["Karnataka"]["suppressed"] is False
    assert by_state["Gujarat"]["suppressed"] is True
    assert by_state["Gujarat"]["note_count"] is None
    assert by_state["Gujarat"]["privacy_message"] == "Not enough notes to show (privacy minimum)"

    # City view as exec: Pune/Nashik/Mumbai visible; Nagpur (2) & Ahmedabad (2) suppressed.
    city_resp = client.get("/dashboard/sentiment?level=city", headers=exec_h)
    assert city_resp.status_code == 200
    by_city = {g["city"]: g for g in city_resp.json()["groups"]}
    assert "FAKE_FREE_TEXT_CITY" not in by_city
    assert by_city["Pune"]["suppressed"] is False
    assert by_city["Nashik"]["suppressed"] is False
    assert by_city["Mumbai"]["suppressed"] is False
    assert by_city["Nagpur"]["suppressed"] is True
    assert by_city["Nagpur"]["privacy_message"] == "Not enough notes to show (privacy minimum)"
    assert by_city["Ahmedabad"]["suppressed"] is True

    # L2 Team A scoping: Nashik cases belong to agent2 (Team B), so Nashik notes must not appear for l2_a.
    l2a_city_resp = client.get("/dashboard/sentiment?level=city", headers=l2a_h)
    assert l2a_city_resp.status_code == 200
    l2a_cities = {g["city"]: g for g in l2a_city_resp.json()["groups"]}
    assert "Nashik" in l2a_cities
    # Wait: Sneha Kulkarni (Nashik) is unassigned DIGITAL -> visible; assigned Nashik cases (agent2) excluded -> only 1 note -> suppressed!
    assert l2a_cities["Nashik"]["suppressed"] is True

    # Case view returns first name and masked case ref only, never note text.
    case_resp = client.get("/dashboard/sentiment?level=case", headers=exec_h)
    assert case_resp.status_code == 200
    case_blob = json.dumps(case_resp.json(), ensure_ascii=False)
    assert "[DEMO]" not in case_blob
    assert "Ramesh Patil" not in case_blob
    assert "CASE-" in case_blob

    # Invalid date range rejected with 400.
    bad_range = client.get("/dashboard/sentiment?from=2026-12-20&to=2026-12-01", headers=exec_h)
    assert bad_range.status_code == 400

    # Cleanup removes only DEMO-M10-* and [DEMO] notes.
    with factory() as session:
        cleanup = cleanup_demo_notes(session)
        assert cleanup["demo_cases_deleted"] == 5
        assert cleanup["notes_deleted"] >= 15
        assert session.query(BorrowerNote).count() == 0
        assert session.query(Case).count() == 12
