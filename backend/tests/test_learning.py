"""Tests for Module 9B outcome data, rule-weight tuning, fairness guard, rescoring, and next actions."""

from __future__ import annotations

import inspect
import json
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from tests.db_helper import create_test_engine  # noqa: E402
from app.core.database import get_db, init_db, utc_now  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case, RiskScore, mark_case_paid_or_closed  # noqa: E402
from app.models.engagement import (  # noqa: E402
    BorrowerNote,
    ContactAttempt,
    Dispute,
    Payment,
    Promise,
    Visit,
)
from app.models.enums import (  # noqa: E402
    CaseChannel,
    CaseOutcome,
    CaseStatus,
    ContactChannel,
    ContactStatus,
    DisputeReasonCode,
    DisputeStatus,
    NoteSentiment,
    NoteSource,
    PaymentMode,
    PaymentStatus,
    PromiseStatus,
    SuggestionStatus,
    UserRole,
)
from app.models.governance import (  # noqa: E402
    DEFAULT_CONFIG_SETTINGS,
    AuditLog,
    ConfigSetting,
    ScoringSuggestion,
)
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402
from app.services.learning import (  # noqa: E402
    _bound_proposed_weight,
    classify_case_outcome,
    cleanup_expired_learning_records,
)
from app.services.scoring import (  # noqa: E402
    ALLOWED_SCORING_FACTORS,
    FACTOR_WEIGHT_CAPS,
    FORBIDDEN_SCORING_INPUTS,
    SCORING_WEIGHTS,
    WEIGHT_CONFIG_KEYS,
    calculate_risk_score,
    get_active_model_version,
    validate_scoring_inputs,
)
from tests.test_masking_policy import assert_no_unmasked_contact_data  # noqa: E402

TEST_SECRET = "test-secret-key-for-recoveriq-module9b-learning"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-module9b"


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        idle_timeout_minutes=15,
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
        environment="test",
    )


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_learning.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    fast_hash = hash_password("Test@123", iterations=1000)

    with factory() as session:
        exec_u = User(username="exec", password_hash=fast_hash, full_name="Exec Demo", role=UserRole.EXECUTIVE)
        session.add(exec_u)
        session.flush()
        l1 = User(username="l1manager", password_hash=fast_hash, full_name="L1 Demo", role=UserRole.L1_MANAGER, manager_id=exec_u.id)
        session.add(l1)
        session.flush()
        l2_a = User(username="l2a", password_hash=fast_hash, full_name="L2 Team A", role=UserRole.L2_MANAGER, manager_id=l1.id)
        l2_b = User(username="l2b", password_hash=fast_hash, full_name="L2 Team B", role=UserRole.L2_MANAGER, manager_id=l1.id)
        session.add_all([l2_a, l2_b])
        session.flush()
        agent1 = User(username="agent1", password_hash=fast_hash, full_name="Agent One", role=UserRole.AGENT, manager_id=l2_a.id, pin_codes=["411030"])
        agent2 = User(username="agent2", password_hash=fast_hash, full_name="Agent Two", role=UserRole.AGENT, manager_id=l2_b.id, pin_codes=["422001"])
        session.add_all([agent1, agent2])
        session.commit()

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


def _headers(factory, settings: Settings, username: str) -> dict[str, str]:
    with factory() as session:
        user = session.query(User).filter_by(username=username).one()
        tok = create_access_token(user_id=user.id, role=user.role, settings=settings)
    return {"Authorization": f"Bearer {tok}"}


def _add_case(
    session: Session,
    *,
    idx: int,
    agent: User | None,
    dpd: int,
    missed_emis: int,
    overdue_amount: Decimal,
    broken_promises: int = 0,
    last_payment_days_ago: int = 30,
    preferred_language: str = "mr",
    state: str = "Maharashtra",
    status: CaseStatus = CaseStatus.ASSIGNED,
    channel: CaseChannel = CaseChannel.FIELD,
    do_not_contact: bool = False,
) -> Case:
    ref = date.today()
    borrower = Borrower(
        full_name=f"Borrower Test {idx}",
        phone=f"987650{idx:04d}",
        email=f"b{idx}@demo.invalid",
        address=f"{idx} Secret Lane",
        city="Pune",
        state=state,
        pin_code="411030",
        preferred_language=preferred_language,
        do_not_contact=do_not_contact,
    )
    session.add(borrower)
    session.flush()
    account = LoanAccount(
        account_number=f"LRN-ACC-{idx:04d}",
        borrower_id=borrower.id,
        loan_amount=overdue_amount * 2,
        emi_amount=Decimal("5000.00"),
        overdue_amount=overdue_amount,
        missed_emis=missed_emis,
        dpd=dpd,
        broken_promises=broken_promises,
        last_payment_date=ref - timedelta(days=last_payment_days_ago),
    )
    session.add(account)
    session.flush()
    score_res = calculate_risk_score(
        dpd=dpd,
        missed_emis=missed_emis,
        overdue_amount=overdue_amount,
        broken_promises=broken_promises,
        last_payment_date=account.last_payment_date,
        reference_date=ref,
    )
    case = Case(
        account_id=account.id,
        status=status,
        channel=channel,
        risk_score=score_res["score"],
        is_default=missed_emis >= 3,
        assigned_agent_id=agent.id if agent else None,
    )
    session.add(case)
    session.flush()
    session.add(
        RiskScore(
            case_id=case.id,
            score=score_res["score"],
            reasons=score_res["reasons"],
            model_version="rules-v1",
        )
    )
    session.flush()
    return case


def _seed_decided_cohort(session: Session, *, count_each: int = 12) -> None:
    """Seed count_each high-DPD negative cases and count_each low-DPD positive cases."""
    agent1 = session.query(User).filter_by(username="agent1").one()
    now = utc_now()
    for i in range(count_each):
        # High DPD -> BROKEN promise / NO_CONTACT (bad outcomes)
        c_bad = _add_case(
            session,
            idx=100 + i,
            agent=agent1,
            dpd=85,
            missed_emis=3,
            overdue_amount=Decimal("40000.00"),
            broken_promises=1,
            last_payment_days_ago=95,
        )
        if i % 2 == 0:
            session.add(
                Promise(
                    case_id=c_bad.id,
                    promised_date=date.today() - timedelta(days=5),
                    promised_amount=Decimal("10000.00"),
                    status=PromiseStatus.BROKEN,
                    created_by=agent1.id,
                    resolved_at=now - timedelta(days=2),
                )
            )
        else:
            session.add(
                ContactAttempt(
                    case_id=c_bad.id,
                    channel=ContactChannel.CALL,
                    status=ContactStatus.SENT,
                    message="No answer",
                    sent_at=now - timedelta(days=2),
                )
            )

        # Low DPD -> PAID_IN_FULL / PARTIAL_PAID (good outcomes)
        c_good = _add_case(
            session,
            idx=200 + i,
            agent=agent1,
            dpd=15,
            missed_emis=1,
            overdue_amount=Decimal("10000.00"),
            broken_promises=0,
            last_payment_days_ago=15,
        )
        pay_amt = Decimal("10000.00") if i % 2 == 0 else Decimal("4000.00")
        p = Payment(
            case_id=c_good.id,
            amount=pay_amt,
            mode=PaymentMode.LINK,
            idempotency_key=f"idem-good-{i}",
            gateway_reference=f"GW-GOOD-{i}",
            status=PaymentStatus.CONFIRMED,
            confirmed_at=now - timedelta(days=1),
        )
        session.add(p)
        session.flush()
        if pay_amt >= Decimal("10000.00"):
            mark_case_paid_or_closed(session, c_good, CaseStatus.PAID, payment_id=p.id)
    session.commit()


def test_scoring_fairness_rejects_protected_attributes() -> None:
    """Language, state, city, pin_code, and protected attributes are strictly absent from scoring."""
    sig_params = {p.lower() for p in inspect.signature(calculate_risk_score).parameters}
    assert sig_params.isdisjoint(FORBIDDEN_SCORING_INPUTS)
    assert set(ALLOWED_SCORING_FACTORS).isdisjoint(FORBIDDEN_SCORING_INPUTS)
    assert set(SCORING_WEIGHTS.keys()) == set(ALLOWED_SCORING_FACTORS)
    assert set(WEIGHT_CONFIG_KEYS.values()).issubset(set(DEFAULT_CONFIG_SETTINGS.keys()))
    for key in DEFAULT_CONFIG_SETTINGS:
        if key.startswith("scoring_weight_"):
            factor = key.removeprefix("scoring_weight_")
            assert factor in ALLOWED_SCORING_FACTORS
            assert factor not in FORBIDDEN_SCORING_INPUTS

    for forbidden in ("language", "preferred_language", "state", "region_of_origin", "religion", "caste", "gender", "pin_code", "city"):
        with pytest.raises(ValueError, match="Fairness guard"):
            validate_scoring_inputs([forbidden])

    # Changing language or state never alters score; calculate_risk_score doesn't even accept them.
    with pytest.raises(TypeError):
        calculate_risk_score(
            dpd=60,
            missed_emis=2,
            overdue_amount=20000,
            language="mr",  # type: ignore[call-arg]
        )
    with pytest.raises(TypeError):
        calculate_risk_score(
            dpd=60,
            missed_emis=2,
            overdue_amount=20000,
            state="Maharashtra",  # type: ignore[call-arg]
        )


def test_outcome_classification_uses_confirmed_data_only(db_session_factory) -> None:
    """All 7 outcome labels classify deterministically; unconfirmed payments never count as PAID."""
    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        now = utc_now()

        # Unconfirmed payment only -> STILL_OPEN
        c_open = _add_case(session, idx=1, agent=agent1, dpd=20, missed_emis=1, overdue_amount=Decimal("5000"))
        session.add(Payment(case_id=c_open.id, amount=Decimal("5000"), mode=PaymentMode.LINK, idempotency_key="u1", status=PaymentStatus.INITIATED))
        session.flush()
        assert classify_case_outcome(
            case=c_open, account=c_open.account, confirmed_paid=Decimal("0"),
            promises=[], visits=[], contacts=[], disputes=[],
        ) == CaseOutcome.STILL_OPEN

        # Full confirmed payment -> PAID_IN_FULL
        assert classify_case_outcome(
            case=c_open, account=c_open.account, confirmed_paid=Decimal("5000"),
            promises=[], visits=[], contacts=[], disputes=[],
        ) == CaseOutcome.PAID_IN_FULL

        # Partial confirmed payment -> PARTIAL_PAID
        assert classify_case_outcome(
            case=c_open, account=c_open.account, confirmed_paid=Decimal("1000"),
            promises=[], visits=[], contacts=[], disputes=[],
        ) == CaseOutcome.PARTIAL_PAID

        # Active dispute -> DISPUTED
        c_disp = _add_case(session, idx=2, agent=agent1, dpd=20, missed_emis=1, overdue_amount=Decimal("5000"), status=CaseStatus.DISPUTED)
        assert classify_case_outcome(
            case=c_disp, account=c_disp.account, confirmed_paid=Decimal("0"),
            promises=[], visits=[], contacts=[], disputes=[Dispute(case_id=c_disp.id, reason="test", status=DisputeStatus.OPEN)],
        ) == CaseOutcome.DISPUTED

        # Kept promise with partial payment -> PROMISE_KEPT
        kept = Promise(case_id=c_open.id, promised_date=date.today(), promised_amount=Decimal("2000"), status=PromiseStatus.KEPT, created_by=agent1.id, resolved_at=now)
        assert classify_case_outcome(
            case=c_open, account=c_open.account, confirmed_paid=Decimal("2000"),
            promises=[kept], visits=[], contacts=[], disputes=[],
        ) == CaseOutcome.PROMISE_KEPT

        # Broken promise -> PROMISE_BROKEN
        broken = Promise(case_id=c_open.id, promised_date=date.today(), promised_amount=Decimal("2000"), status=PromiseStatus.BROKEN, created_by=agent1.id, resolved_at=now)
        assert classify_case_outcome(
            case=c_open, account=c_open.account, confirmed_paid=Decimal("0"),
            promises=[broken], visits=[], contacts=[], disputes=[],
        ) == CaseOutcome.PROMISE_BROKEN

        # Unanswered calls only -> NO_CONTACT
        unans = ContactAttempt(case_id=c_open.id, channel=ContactChannel.CALL, status=ContactStatus.SENT, message="No answer", sent_at=now)
        assert classify_case_outcome(
            case=c_open, account=c_open.account, confirmed_paid=Decimal("0"),
            promises=[], visits=[], contacts=[unans], disputes=[],
        ) == CaseOutcome.NO_CONTACT


def test_min_sample_rule_and_delta_cap(client: TestClient, db_session_factory, test_settings: Settings) -> None:
    """No suggestion fires below learning_min_cases (default 20), and bounds hold strictly."""
    l1_hdrs = _headers(db_session_factory, test_settings, "l1manager")

    # 18 decided cases (9 bad + 9 good) < 20 minimum.
    with db_session_factory() as session:
        _seed_decided_cohort(session, count_each=9)

    run_low = client.post("/learning/run", headers=l1_hdrs)
    assert run_low.status_code == 200
    body_low = run_low.json()
    assert body_low["enough_data"] is False
    assert body_low["decided_cases"] == 18
    assert body_low["min_cases"] == 20
    assert body_low["created_count"] == 0
    assert "Not enough data yet" in body_low["message"]
    assert client.get("/learning/suggestions", headers=l1_hdrs).json()["total"] == 0

    # Inward rounding check for +-20% cap and [0, factor_cap].
    for factor, cap in FACTOR_WEIGHT_CAPS.items():
        assert _bound_proposed_weight(35.0, factor, 0.95) <= min(cap, 42.0)
        assert _bound_proposed_weight(35.0, factor, -0.95) >= 28.0
        assert _bound_proposed_weight(1.0, factor, -0.99) >= 0.0
        assert _bound_proposed_weight(cap - 0.5, factor, 0.99) <= cap


def test_learning_rbac_approve_reject_replay_rescore_and_privacy(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """Full lifecycle: RBAC, superseding PENDING, reject changes nothing, approve bumps version, rescore keeps history."""
    with db_session_factory() as session:
        _seed_decided_cohort(session, count_each=12)

    agent_hdrs = _headers(db_session_factory, test_settings, "agent1")
    l2_hdrs = _headers(db_session_factory, test_settings, "l2a")
    l1_hdrs = _headers(db_session_factory, test_settings, "l1manager")
    exec_hdrs = _headers(db_session_factory, test_settings, "exec")

    # RBAC checks.
    assert client.get("/learning/outcomes", headers=agent_hdrs).status_code == 403
    assert client.get("/learning/suggestions", headers=agent_hdrs).status_code == 403
    assert client.post("/learning/run", headers=agent_hdrs).status_code == 403
    assert client.post("/learning/run", headers=l2_hdrs).status_code == 403
    assert client.post("/learning/rescore", headers=l2_hdrs).status_code == 403
    assert client.get("/learning/outcomes", headers=l2_hdrs).status_code == 200
    assert client.get("/learning/suggestions", headers=l2_hdrs).status_code == 200

    # Cannot bypass manager review via PUT /config/settings.
    assert client.put("/config/settings", headers=l1_hdrs, json={"scoring_weight_dpd": 50}).status_code == 422
    assert client.put("/config/settings", headers=exec_hdrs, json={"scoring_model_version": "rules-v99"}).status_code == 422

    # First run creates PENDING suggestions.
    run1 = client.post("/learning/run", headers=l1_hdrs)
    assert run1.status_code == 200
    b1 = run1.json()
    assert b1["enough_data"] is True
    assert b1["created_count"] >= 1
    for sug in b1["suggestions"]:
        assert sug["status"] == "PENDING"
        assert abs(sug["proposed_weight"] - sug["current_weight"]) <= 0.20 * sug["current_weight"] + 1e-6
        assert 0.0 <= sug["proposed_weight"] <= FACTOR_WEIGHT_CAPS[sug["factor"]]
        assert_no_unmasked_contact_data(sug, raw_accounts=["LRN-ACC-"], raw_addresses=["Secret Lane"])

    # Second run supersedes older PENDING suggestions for same factor.
    run2 = client.post("/learning/run", headers=exec_hdrs)
    assert run2.status_code == 200
    b2 = run2.json()
    assert b2["superseded_count"] == b1["created_count"]

    pending = client.get("/learning/suggestions?status=PENDING", headers=l1_hdrs).json()["items"]
    assert len({s["factor"] for s in pending}) == len(pending)

    # L2 cannot decide; note is required; extra keys rejected.
    target = next(s for s in pending if s["factor"] == "dpd")
    assert client.post(
        f"/learning/suggestions/{target['id']}/decide",
        headers=l2_hdrs,
        json={"decision": "APPROVE", "note": "Trying to bypass"},
    ).status_code == 403
    assert client.post(
        f"/learning/suggestions/{target['id']}/decide",
        headers=l1_hdrs,
        json={"decision": "APPROVE", "note": "  "},
    ).status_code == 422
    assert client.post(
        f"/learning/suggestions/{target['id']}/decide",
        headers=l1_hdrs,
        json={"decision": "APPROVE", "note": "Valid note", "extra": 1},
    ).status_code == 422

    # REJECT another factor -> changes zero weights and keeps rules-v1.
    other = next(s for s in pending if s["factor"] != "dpd")
    rej = client.post(
        f"/learning/suggestions/{other['id']}/decide",
        headers=l1_hdrs,
        json={"decision": "REJECT", "note": "Keep baseline weight for now"},
    )
    assert rej.status_code == 200
    assert rej.json()["model_version"] == "rules-v1"
    assert rej.json()["weights_changed"] is False

    # Replay decision on rejected row -> 409.
    assert client.post(
        f"/learning/suggestions/{other['id']}/decide",
        headers=l1_hdrs,
        json={"decision": "APPROVE", "note": "Replay attempt"},
    ).status_code == 409

    # Tampered >20% proposed weight in DB is blocked at approval time.
    with db_session_factory() as session:
        bad_sug = ScoringSuggestion(
            factor="overdue_amount",
            current_weight=15.0,
            proposed_weight=39.0,  # +160%, exceeds +-20%
            evidence={},
            status=SuggestionStatus.PENDING,
        )
        session.add(bad_sug)
        session.commit()
        bad_id = bad_sug.id
    assert client.post(
        f"/learning/suggestions/{bad_id}/decide",
        headers=exec_hdrs,
        json={"decision": "APPROVE", "note": "Testing tampered weight guard"},
    ).status_code == 400

    # APPROVE valid DPD suggestion -> updates weight, bumps version to rules-v2, does NOT auto-rescore.
    with db_session_factory() as session:
        before_history_count = session.query(RiskScore).count()
        paid_case = session.query(Case).filter(Case.status == CaseStatus.PAID).first()
        assert paid_case is not None
        paid_case_id = paid_case.id
        paid_history_before = session.query(RiskScore).filter(RiskScore.case_id == paid_case_id).count()

    approve_resp = client.post(
        f"/learning/suggestions/{target['id']}/decide",
        headers=l1_hdrs,
        json={"decision": "APPROVE", "note": "Evidence confirms higher DPD weight 9876543210"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["model_version"] == "rules-v2"
    assert approve_resp.json()["weights_changed"] is True
    assert "9876543210" not in approve_resp.json()["suggestion"]["decision_note"]

    with db_session_factory() as session:
        assert get_active_model_version(session) == "rules-v2"
        assert session.query(RiskScore).count() == before_history_count  # no auto-rescore!
        cfg_dpd = session.query(ConfigSetting).filter_by(key="scoring_weight_dpd").one()
        assert float(cfg_dpd.value) == target["proposed_weight"]

    # Next CSV intake uses approved weight and rules-v2.
    csv_body = (
        "account_number,full_name,phone,email,address,city,state,pin_code,preferred_language,"
        "loan_amount,emi_amount,overdue_amount,missed_emis,dpd,last_payment_date,broken_promises\n"
        f"NEW-V2-0001,Test V2,9811112222,v2@demo.invalid,1 Road,Pune,Maharashtra,411030,en,"
        f"100000,5000,10000,0,90,{(date.today() - timedelta(days=1)).isoformat()},0\n"
    ).encode("utf-8")
    intake_resp = client.post(
        "/cases/intake",
        headers=l1_hdrs,
        files={"file": ("v2.csv", csv_body, "text/csv")},
    )
    assert intake_resp.status_code == 200
    with db_session_factory() as session:
        new_acc = session.query(LoanAccount).filter_by(account_number="NEW-V2-0001").one()
        new_case = session.query(Case).filter_by(account_id=new_acc.id).one()
        latest_rs = session.query(RiskScore).filter_by(case_id=new_case.id).order_by(RiskScore.id.desc()).first()
        assert latest_rs is not None
        assert latest_rs.model_version == "rules-v2"

    # Explicit rescore updates open cases only, appends history, skips PAID/CLOSED.
    rescore_resp = client.post("/learning/rescore", headers=l1_hdrs)
    assert rescore_resp.status_code == 200
    rbody = rescore_resp.json()
    assert rbody["model_version"] == "rules-v2"
    assert rbody["skipped_closed_count"] >= 1
    assert rbody["rescored_count"] >= 1
    assert_no_unmasked_contact_data(rbody, raw_accounts=["LRN-ACC-"], raw_addresses=["Secret Lane"])

    with db_session_factory() as session:
        paid_history_after = session.query(RiskScore).filter(RiskScore.case_id == paid_case_id).count()
        assert paid_history_after == paid_history_before
        ok, broken_id = verify_audit_chain(session)
        assert ok is True and broken_id is None
        learning_audits = (
            session.query(AuditLog)
            .filter(AuditLog.action.in_(["LEARNING_RUN", "LEARNING_WEIGHT_APPROVED", "LEARNING_WEIGHT_REJECTED", "CASES_RESCORED"]))
            .all()
        )
        assert len(learning_audits) >= 4
        for row in learning_audits:
            blob = json.dumps(row.details or {})
            assert "9876543210" not in blob
            assert "Secret Lane" not in blob
            assert "LRN-ACC-" not in blob
            assert "Borrower Test" not in blob


def test_next_actions_rules_rbac_and_no_note_leak(
    client: TestClient,
    db_session_factory,
    test_settings: Settings,
) -> None:
    """GET /cases/{id}/next-actions enforces scope, triggers rules, and never echoes raw note text."""
    with db_session_factory() as session:
        agent1 = session.query(User).filter_by(username="agent1").one()
        c = _add_case(
            session,
            idx=50,
            agent=agent1,
            dpd=90,
            missed_emis=3,
            overdue_amount=Decimal("25000"),
            broken_promises=2,
            do_not_contact=True,
        )
        secret_note = "Borrower hospital medical emergency contact 9876543210"
        session.add(
            BorrowerNote(
                case_id=c.id,
                agent_id=agent1.id,
                text=secret_note,
                language="en",
                source=NoteSource.TYPED,
                reason_code="MEDICAL",
                sentiment=NoteSentiment.NEGATIVE,
                sentiment_score=-0.5,
            )
        )
        for n in range(3):
            session.add(
                ContactAttempt(
                    case_id=c.id,
                    channel=ContactChannel.WHATSAPP,
                    status=ContactStatus.SENT,
                    message=f"Mock nudge {n}",
                    sent_at=utc_now() - timedelta(days=n + 1),
                )
            )
        session.commit()
        cid = c.id

    a1 = _headers(db_session_factory, test_settings, "agent1")
    a2 = _headers(db_session_factory, test_settings, "agent2")
    l2_b = _headers(db_session_factory, test_settings, "l2b")
    l2_a = _headers(db_session_factory, test_settings, "l2a")

    assert client.get(f"/cases/{cid}/next-actions", headers=a2).status_code == 403
    assert client.get(f"/cases/{cid}/next-actions", headers=l2_b).status_code == 403
    assert client.get(f"/cases/{cid}/next-actions", headers=l2_a).status_code == 200

    resp = client.get(f"/cases/{cid}/next-actions", headers=a1)
    assert resp.status_code == 200
    body = resp.json()
    rule_ids = {s["rule_id"] for s in body["suggestions"]}
    assert "broken_promise_twice" in rule_ids
    assert "unanswered_digital_nudges" in rule_ids
    assert "hardship_note" in rule_ids
    assert "opted_out_field_only" in rule_ids
    assert "high_dpd_no_visit" in rule_ids
    assert "negative_sentiment_note" in rule_ids
    blob = json.dumps(body)
    assert "hospital" not in blob.lower()
    assert "9876543210" not in blob
    assert_no_unmasked_contact_data(body, raw_accounts=["LRN-ACC-"], raw_addresses=["Secret Lane"])


def test_learning_retention_prunes_old_rejected_only(db_session_factory) -> None:
    """Retention cleanup removes old REJECTED suggestions only, preserving APPROVED and PENDING."""
    with db_session_factory() as session:
        now = utc_now()
        old_ts = now - timedelta(days=400)
        fresh_ts = now - timedelta(days=10)
        session.add_all(
            [
                ScoringSuggestion(factor="dpd", current_weight=35, proposed_weight=40, evidence={}, status=SuggestionStatus.REJECTED, created_at=old_ts, decided_at=old_ts),
                ScoringSuggestion(factor="dpd", current_weight=35, proposed_weight=40, evidence={}, status=SuggestionStatus.APPROVED, created_at=old_ts, decided_at=old_ts),
                ScoringSuggestion(factor="dpd", current_weight=35, proposed_weight=40, evidence={}, status=SuggestionStatus.PENDING, created_at=old_ts),
                ScoringSuggestion(factor="dpd", current_weight=35, proposed_weight=40, evidence={}, status=SuggestionStatus.REJECTED, created_at=fresh_ts, decided_at=fresh_ts),
            ]
        )
        session.commit()

        res = cleanup_expired_learning_records(session, retention_days=365, now=now)
        assert res["deleted_suggestions"] == 1
        remaining = session.query(ScoringSuggestion).all()
        assert len(remaining) == 3
        assert {r.status for r in remaining} == {
            SuggestionStatus.APPROVED,
            SuggestionStatus.PENDING,
            SuggestionStatus.REJECTED,
        }
