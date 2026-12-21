"""Tests for Module 3 CSV case intake, explainable risk scoring, queue, and masking."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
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
from app.models.cases import Case, RiskScore  # noqa: E402
from app.models.enums import CaseStatus, UserRole  # noqa: E402
from app.models.governance import AuditLog, ConfigSetting  # noqa: E402
from app.models.users import User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.intake import process_case_intake_csv  # noqa: E402
from app.services.scoring import calculate_risk_score, get_score_band  # noqa: E402
from app.utils.masking import mask_address, mask_email, mask_phone  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-module3-only"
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
    """Create an isolated SQLite DB with the 5 hierarchy users (fast test PBKDF2 rounds)."""
    db_path = tmp_path / "test_module3.db"
    engine = create_test_engine(db_path)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    fast_hash = hash_password("Test@123", iterations=1000)
    with factory() as session:
        exec_u = User(username="exec", password_hash=fast_hash, full_name="Exec", role=UserRole.EXECUTIVE, pin_codes=[])
        session.add(exec_u)
        session.flush()
        l1 = User(username="l1manager", password_hash=fast_hash, full_name="L1", role=UserRole.L1_MANAGER, manager_id=exec_u.id, pin_codes=["411030", "411001", "422001"])
        session.add(l1)
        session.flush()
        l2 = User(username="l2manager", password_hash=fast_hash, full_name="L2", role=UserRole.L2_MANAGER, manager_id=l1.id, pin_codes=["411030", "411001", "422001"])
        session.add(l2)
        session.flush()
        a1 = User(username="agent1", password_hash=fast_hash, full_name="Agent 1", role=UserRole.AGENT, manager_id=l2.id, pin_codes=["411030", "411001"])
        a2 = User(username="agent2", password_hash=fast_hash, full_name="Agent 2", role=UserRole.AGENT, manager_id=l2.id, pin_codes=["422001"])
        session.add_all([a1, a2])
        session.commit()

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


def test_mask_phone_variants() -> None:
    """Phone masking reveals only the first 2 and last 3 digits."""
    assert mask_phone("9876543210") == "98XXXXX210"
    assert mask_phone("+91-9876543210") == "98XXXXX210"
    assert mask_phone("1234") == "XXXX"
    assert mask_phone(None) == ""


def test_scoring_demo_ranges_bands_and_bounds() -> None:
    """Ramesh lands in 85-92, Sneha lands in 18-26, and scores clamp to 0-100."""
    ref_date = date(2026, 12, 19)

    ramesh = calculate_risk_score(
        dpd=92,
        missed_emis=3,
        overdue_amount=Decimal("48000"),
        broken_promises=1,
        last_payment_date=ref_date - timedelta(days=120),
        reference_date=ref_date,
    )
    assert 85 <= ramesh["score"] <= 92
    assert get_score_band(ramesh["score"]) == "HIGH"
    assert any("DPD 92 days" in r for r in ramesh["reasons"])
    assert any("3 missed EMIs" in r for r in ramesh["reasons"])
    assert any("1 broken promise" in r for r in ramesh["reasons"])

    sneha = calculate_risk_score(
        dpd=12,
        missed_emis=1,
        overdue_amount=Decimal("6500"),
        broken_promises=0,
        last_payment_date=ref_date - timedelta(days=45),
        reference_date=ref_date,
    )
    assert 18 <= sneha["score"] <= 26
    assert get_score_band(sneha["score"]) == "LOW"
    assert sneha["reasons"]

    extreme = calculate_risk_score(
        dpd=500,
        missed_emis=12,
        overdue_amount=Decimal("900000"),
        broken_promises=9,
        last_payment_date=None,
        reference_date=ref_date,
    )
    assert extreme["score"] == 100
    assert get_score_band(59) == "MEDIUM"
    assert get_score_band(35) == "MEDIUM"
    assert get_score_band(60) == "HIGH"
    assert get_score_band(34) == "LOW"


def test_csv_intake_deduplicates_skips_bad_rows_and_grows_history(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Uploading sample_cases.csv twice creates 12 cases once, skips 2 bad rows, and appends score history."""
    mgr_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    csv_bytes = SAMPLE_CSV_PATH.read_bytes()

    first = client.post(
        "/cases/intake",
        headers=mgr_headers,
        files={"file": ("sample_cases.csv", csv_bytes, "text/csv")},
    )
    assert first.status_code == 200
    summary1 = first.json()
    assert summary1["created"] == 12
    assert summary1["updated"] == 0
    assert summary1["duplicates_blocked"] == 0
    assert len(summary1["skipped"]) == 2
    assert summary1["skipped"][0]["row"] == 14
    assert "pin_code" in summary1["skipped"][0]["reason"]
    assert "overdue_amount" in summary1["skipped"][0]["reason"]
    assert summary1["skipped"][1]["row"] == 15
    assert "phone" in summary1["skipped"][1]["reason"]
    assert "last_payment_date" in summary1["skipped"][1]["reason"]

    # Second upload of the same CSV creates ZERO duplicates and appends score history.
    second = client.post(
        "/cases/intake",
        headers=mgr_headers,
        files={"file": ("sample_cases.csv", csv_bytes, "text/csv")},
    )
    assert second.status_code == 200
    summary2 = second.json()
    assert summary2["created"] == 0
    assert summary2["updated"] == 12
    assert summary2["duplicates_blocked"] == 12
    assert len(summary2["skipped"]) == 2

    with db_session_factory() as session:
        cases = session.query(Case).all()
        assert len(cases) == 12
        for case in cases:
            assert case.status == CaseStatus.NEW
            assert case.channel is None
            assert 0 <= case.risk_score <= 100
        assert session.query(RiskScore).count() == 24


def test_intake_validation_errors_and_agent_forbidden(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Agents get 403 on intake; bad file type, empty file, and missing columns return 400."""
    agent_headers = _headers_for(db_session_factory, test_settings, "agent1")
    csv_bytes = SAMPLE_CSV_PATH.read_bytes()

    forbidden = client.post(
        "/cases/intake",
        headers=agent_headers,
        files={"file": ("sample_cases.csv", csv_bytes, "text/csv")},
    )
    assert forbidden.status_code == 403

    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    assert (
        client.post(
            "/cases/intake",
            headers=exec_headers,
            files={"file": ("notes.txt", b"hello", "text/plain")},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/cases/intake",
            headers=exec_headers,
            files={"file": ("empty.csv", b"", "text/csv")},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/cases/intake",
            headers=exec_headers,
            files={"file": ("missing.csv", b"account_number,full_name\nA1,Test\n", "text/csv")},
        ).status_code
        == 400
    )


def test_is_default_follows_configurable_threshold(db_session_factory) -> None:
    """is_default uses config_settings.default_missed_emis and reacts to config changes."""
    csv_content = (
        CSV_HEADER
        + "DEMO-CFG-1,Config Test,9800011122,cfg@demo.invalid,1 Rd,Pune,Maharashtra,411030,en,"
        "100000,5000,10000,2,40,2026-11-01,0\n"
    ).encode("utf-8")

    with db_session_factory() as session:
        exec_user = session.query(User).filter_by(username="exec").one()
        process_case_intake_csv(session, content=csv_content, actor=exec_user, reference_date=date(2026, 12, 19))
        case = session.query(Case).one()
        assert case.is_default is False  # 2 < default 3

        setting = session.query(ConfigSetting).filter_by(key="default_missed_emis").one()
        setting.value = "2"
        session.commit()

        process_case_intake_csv(session, content=csv_content, actor=exec_user, reference_date=date(2026, 12, 19))
        session.refresh(case)
        assert case.is_default is True  # 2 >= updated threshold 2
        assert session.query(RiskScore).filter_by(case_id=case.id).count() == 2


def test_ranked_queue_filters_visibility_masking_and_audit_chain(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Queue sorts by risk_score DESC, enforces role visibility, masks phones, and keeps clean audit chain."""
    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    client.post(
        "/cases/intake",
        headers=exec_headers,
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )

    # Assign highest-scoring case to agent1 and another case to agent2 for visibility checks.
    with db_session_factory() as session:
        a1 = session.query(User).filter_by(username="agent1").one()
        a2 = session.query(User).filter_by(username="agent2").one()
        ordered = session.query(Case).order_by(Case.risk_score.desc(), Case.id.asc()).all()
        case_for_a1 = ordered[0]
        case_for_a2 = ordered[1]
        case_for_a1.assigned_agent_id = a1.id
        case_for_a2.assigned_agent_id = a2.id
        session.commit()
        a1_case_id = case_for_a1.id
        a2_case_id = case_for_a2.id

    # Executive sees all 12 sorted descending by risk_score, phones masked.
    all_resp = client.get("/cases?page=1&page_size=20", headers=exec_headers)
    assert all_resp.status_code == 200
    items = all_resp.json()["items"]
    assert all_resp.json()["total"] == 12
    scores = [item["risk_score"] for item in items]
    assert scores == sorted(scores, reverse=True)
    for item in items:
        assert "XXXXX" in item["phone"]
        assert "9876543210" not in item["phone"]

    # Filters + pagination
    pune_defaults = client.get("/cases?pin_code=411030&is_default=true&min_score=60&status=NEW", headers=exec_headers)
    assert pune_defaults.status_code == 200
    assert pune_defaults.json()["total"] == 1
    assert pune_defaults.json()["items"][0]["borrower_name"] == "Ramesh Patil"
    assert 85 <= pune_defaults.json()["items"][0]["risk_score"] <= 92

    page_resp = client.get("/cases?page=2&page_size=5", headers=exec_headers)
    assert page_resp.status_code == 200
    assert len(page_resp.json()["items"]) == 5

    # Agent1 sees only their own assigned case and cannot read agent2's case detail.
    a1_list = client.get("/cases", headers=agent1_headers)
    assert a1_list.status_code == 200
    assert a1_list.json()["total"] == 1
    assert a1_list.json()["items"][0]["id"] == a1_case_id
    assert client.get(f"/cases/{a1_case_id}", headers=agent1_headers).status_code == 200
    assert client.get(f"/cases/{a2_case_id}", headers=agent1_headers).status_code == 403

    # L2 Manager sees team tree + unassigned (all 12 in this hierarchy).
    l2_list = client.get("/cases", headers=l2_headers)
    assert l2_list.status_code == 200
    assert l2_list.json()["total"] == 12

    # Detail endpoint checks masked phone, reasons, history, and 404.
    detail = client.get(f"/cases/{a1_case_id}", headers=exec_headers)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert "XXXXX" in detail_body["borrower"]["phone"]
    assert len(detail_body["reasons"]) >= 1
    assert len(detail_body["score_history"]) == 1
    assert client.get("/cases/999999", headers=exec_headers).status_code == 404

    # Audit events exist, contain no PII, and hash chain verifies.
    with db_session_factory() as session:
        logs = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        actions = {row.action for row in logs}
        assert {"CASE_INTAKE", "CASE_CREATED", "SCORE_CALCULATED"}.issubset(actions)
        valid, broken_id = verify_audit_chain(session)
        assert valid is True
        assert broken_id is None

        for row in logs:
            blob = json.dumps(row.details or {})
            assert "Ramesh Patil" not in blob
            assert "9876543210" not in blob
            assert "DEMO-ACC-0001" not in blob
            assert "ramesh.patil@demo.invalid" not in blob


def test_ranked_queue_tie_break_order(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Equal risk_score orders by dpd DESC, then overdue_amount DESC, then id ASC."""
    from app.models.users import Borrower, LoanAccount

    exec_headers = _headers_for(db_session_factory, test_settings, "exec")

    with db_session_factory() as session:
        borrower = Borrower(
            full_name="Tie Break Demo",
            phone="9800001122",
            email="tie@demo.invalid",
            address="1 Demo Lane",
            city="Pune",
            state="Maharashtra",
            pin_code="411030",
            preferred_language="en",
        )
        session.add(borrower)
        session.flush()

        specs = [
            ("TIE-LOW-DPD", 30, Decimal("50000.00")),
            ("TIE-HIGH-DPD-LOW-AMT", 60, Decimal("10000.00")),
            ("TIE-HIGH-DPD-HIGH-AMT-FIRST", 60, Decimal("25000.00")),
            ("TIE-HIGH-DPD-HIGH-AMT-SECOND", 60, Decimal("25000.00")),
        ]
        created_ids: dict[str, int] = {}
        for acc_no, dpd, overdue in specs:
            acc = LoanAccount(
                account_number=acc_no,
                borrower_id=borrower.id,
                loan_amount=Decimal("100000.00"),
                emi_amount=Decimal("5000.00"),
                overdue_amount=overdue,
                missed_emis=2,
                dpd=dpd,
            )
            session.add(acc)
            session.flush()
            case = Case(
                account_id=acc.id,
                status=CaseStatus.NEW,
                risk_score=50,
                is_default=False,
            )
            session.add(case)
            session.flush()
            created_ids[acc_no] = case.id
        session.commit()

    resp = client.get("/cases?page=1&page_size=20", headers=exec_headers)
    assert resp.status_code == 200
    ordered_ids = [item["id"] for item in resp.json()["items"]]
    assert ordered_ids == [
        created_ids["TIE-HIGH-DPD-HIGH-AMT-FIRST"],
        created_ids["TIE-HIGH-DPD-HIGH-AMT-SECOND"],
        created_ids["TIE-HIGH-DPD-LOW-AMT"],
        created_ids["TIE-LOW-DPD"],
    ]
    assert all("account_number" not in item for item in resp.json()["items"])
    assert created_ids["TIE-HIGH-DPD-HIGH-AMT-FIRST"] < created_ids["TIE-HIGH-DPD-HIGH-AMT-SECOND"]


def test_mask_email_and_address_helpers() -> None:
    """Email keeps first char + domain; address keeps city and pin code only."""
    assert mask_email("ramesh.patil@demo.invalid") == "r*****@demo.invalid"
    assert mask_email("a@example.org") == "a*****@example.org"
    assert mask_email("not-an-email") == "*****"
    assert mask_email("") == ""
    assert mask_email(None) is None

    assert mask_address("Pune", "411030") == "Pune, 411030"
    assert mask_address("Nashik", None) == "Nashik"
    assert mask_address("", "422001") == "422001"
    assert mask_address(None, "") is None


def test_agent_role_masks_email_and_street_address_while_manager_keeps_full_view(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """AGENT gets masked email and city+pin address; managers keep fuller view for now."""
    from app.models.users import LoanAccount

    exec_headers = _headers_for(db_session_factory, test_settings, "exec")
    l2_headers = _headers_for(db_session_factory, test_settings, "l2manager")
    agent1_headers = _headers_for(db_session_factory, test_settings, "agent1")

    client.post(
        "/cases/intake",
        headers=exec_headers,
        files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )

    with db_session_factory() as session:
        a1 = session.query(User).filter_by(username="agent1").one()
        ramesh = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == "DEMO-ACC-0001")
            .one()
        )
        ramesh.assigned_agent_id = a1.id
        session.commit()
        ramesh_id = ramesh.id

    agent_detail = client.get(f"/cases/{ramesh_id}", headers=agent1_headers)
    assert agent_detail.status_code == 200
    agent_borrower = agent_detail.json()["borrower"]
    assert agent_borrower["email"] == "r*****@demo.invalid"
    assert "ramesh.patil" not in agent_borrower["email"]
    assert agent_borrower["address"] == "Pune, 411030"
    assert "Sadashiv Peth" not in agent_borrower["address"]
    assert agent_detail.json()["account"]["masked_account"] == "XXXX-0001"
    assert "account_number" not in agent_detail.json()["account"]
    assert "DEMO-ACC-0001" not in json.dumps(agent_detail.json())

    agent_list = client.get("/cases", headers=agent1_headers)
    assert agent_list.status_code == 200
    list_blob = json.dumps(agent_list.json())
    assert "ramesh.patil@demo.invalid" not in list_blob
    assert "Sadashiv Peth" not in list_blob

    l2_detail = client.get(f"/cases/{ramesh_id}", headers=l2_headers)
    assert l2_detail.status_code == 200
    l2_borrower = l2_detail.json()["borrower"]
    assert l2_borrower["email"] == "r*****@demo.invalid"
    assert l2_borrower["address"] == "Pune, 411030"
    assert l2_detail.json()["account"]["masked_account"] == "XXXX-0001"
    assert "DEMO-ACC-0001" not in json.dumps(l2_detail.json())
