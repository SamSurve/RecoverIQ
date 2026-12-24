"""Tests for Module 10 multilingual reminder templates (en, hi, mr), fallback, and fair-practice blocklist."""

from __future__ import annotations

import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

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
from app.models.enums import ContactChannel, UserRole  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.nudge_templates import (  # noqa: E402
    load_nudge_templates,
    render_nudge_message,
    render_promise_reminder_message,
    render_receipt_message,
    resolve_template_language,
)

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-multilingual-nudges"
TEST_WEBHOOK_SECRET = "test-webhook-secret-for-recoveriq-multilingual"

THREAT_AND_SHAMING_BLOCKLIST = (
    # English
    "legal action",
    "arrest",
    "jail",
    "police",
    "court",
    "seize",
    "blacklist",
    "defaulter",
    "shame",
    "final warning",
    "criminal",
    "visit your neighbors",
    "inform your employer",
    # Hindi / Devanagari
    "गिरफ्तार",
    "जेल",
    "पुलिस",
    "कानूनी कार्रवाई",
    "जब्त",
    "अंतिम चेतावनी",
    "बदनाम",
    "शर्म",
    "अपराधी",
    # Marathi / Devanagari
    "अटक",
    "तुरुंग",
    "पोलीस",
    "कायदेशीर कारवाई",
    "अंतिम इशारा",
    "बदनामी",
    "गुन्हेगार",
    "लाज",
)


def test_template_meta_disclaimer_and_language_fallback() -> None:
    """Templates carry native-speaker review disclaimer and fall back unknown languages to English."""
    data = load_nudge_templates()
    assert "reviewed by a native speaker" in data["_meta"]["status"].lower()
    assert resolve_template_language("en") == "en"
    assert resolve_template_language("hi") == "hi"
    assert resolve_template_language("mr") == "mr"
    assert resolve_template_language("hi-IN") == "hi"
    assert resolve_template_language("ta") == "en"
    assert resolve_template_language("unknown") == "en"
    assert resolve_template_language(None) == "en"


@pytest.mark.parametrize("lang", ["en", "hi", "mr"])
@pytest.mark.parametrize("channel", [ContactChannel.WHATSAPP, ContactChannel.SMS, ContactChannel.EMAIL])
def test_all_templates_include_link_amount_opt_out_and_zero_threats(
    lang: str,
    channel: ContactChannel,
) -> None:
    """Every language & channel template includes link, amount, STOP opt-out, and no threatening words."""
    link = "https://demo.recoveriq.local/pay/test-token-123"
    nudge = render_nudge_message(
        channel=channel,
        borrower_name="Sneha Kulkarni",
        amount_due=Decimal("6500.00"),
        payment_link=link,
        language=lang,
    )
    promise = render_promise_reminder_message(
        channel=channel,
        borrower_name="Sneha Kulkarni",
        promised_amount=Decimal("6500.00"),
        promised_date="2026-12-25",
        payment_link=link,
        language=lang,
    )
    receipt = render_receipt_message(
        borrower_name="Sneha Kulkarni",
        receipt_number="RCPT-20261220-000001",
        amount=Decimal("6500.00"),
        masked_account="XXXX-0002",
        language=lang,
    )

    for text_body in (nudge, promise):
        assert link in text_body
        assert "6,500.00" in text_body
        assert "STOP" in text_body
        assert "MOCK" in text_body
        lowered = text_body.lower()
        for banned in THREAT_AND_SHAMING_BLOCKLIST:
            assert banned not in lowered, f"Banned phrase {banned!r} found in {lang}/{channel.value}: {text_body}"

    assert "RCPT-20261220-000001" in receipt
    assert "STOP" in receipt
    lowered_receipt = receipt.lower()
    for banned in THREAT_AND_SHAMING_BLOCKLIST:
        assert banned not in lowered_receipt


def test_nudge_endpoint_uses_borrower_preferred_language_and_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /cases/{id}/nudges renders hi/mr/en, falls back unknown codes to en, and stores language."""
    db_file = tmp_path / "test_multilingual.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        gateway_webhook_secret=TEST_WEBHOOK_SECRET,
        environment="test",
    )

    with factory() as session:
        exec_u = User(username="exec", password_hash=hash_password("Pass123!"), full_name="Exec", role=UserRole.EXECUTIVE)
        session.add(exec_u)
        session.commit()
        token = create_access_token(user_id=exec_u.id, role=exec_u.role, settings=settings)

    def _override_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(app_main, "init_db", lambda: None)
    app_main.app.dependency_overrides[get_db] = _override_db
    app_main.app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app_main.app) as client:
            headers = {"Authorization": f"Bearer {token}"}
            assert client.post(
                "/cases/intake?auto_route=true",
                headers=headers,
                files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
            ).status_code == 200

            with factory() as session:
                sneha = (
                    session.query(Case)
                    .join(LoanAccount, Case.account_id == LoanAccount.id)
                    .filter(LoanAccount.account_number == "DEMO-ACC-0002")
                    .one()
                )
                sneha_id = sneha.id
                priya = (
                    session.query(Case)
                    .join(LoanAccount, Case.account_id == LoanAccount.id)
                    .filter(LoanAccount.account_number == "DEMO-ACC-0004")
                    .one()
                )
                priya_id = priya.id
                anjali = (
                    session.query(Case)
                    .join(LoanAccount, Case.account_id == LoanAccount.id)
                    .filter(LoanAccount.account_number == "DEMO-ACC-0012")
                    .one()
                )
                anjali.account.borrower.preferred_language = "zz"  # unknown -> fallback en
                anjali_id = anjali.id
                session.commit()

            daytime_ist = (
                datetime.now(ZoneInfo("Asia/Kolkata"))
                .replace(hour=10, minute=0, second=0, microsecond=0)
                .isoformat()
            )
            # Sneha (mr)
            r_mr = client.post(f"/cases/{sneha_id}/nudges", headers=headers, json={"at": daytime_ist})
            assert r_mr.status_code == 200
            assert r_mr.json()["language"] == "mr"
            pay_tok = r_mr.json()["payment_link"]["token"]
            pay_info = client.get(f"/pay/{pay_tok}")
            assert pay_info.status_code == 200
            assert pay_info.json()["preferred_language"] == "mr"

            # Priya (hi)
            r_hi = client.post(f"/cases/{priya_id}/nudges", headers=headers, json={"at": daytime_ist})
            assert r_hi.status_code == 200
            assert r_hi.json()["language"] == "hi"
            hi_hist = client.get(f"/cases/{priya_id}/contact-attempts", headers=headers).json()["items"]
            assert hi_hist[0]["language"] == "hi"
            assert "विनम्र अनुस्मारक" in hi_hist[0]["message"]

            # Anjali (unknown 'zz' -> fallback 'en')
            r_en = client.post(f"/cases/{anjali_id}/nudges", headers=headers, json={"at": daytime_ist})
            assert r_en.status_code == 200
            assert r_en.json()["language"] == "en"
            en_hist = client.get(f"/cases/{anjali_id}/contact-attempts", headers=headers).json()["items"]
            assert en_hist[0]["language"] == "en"
            assert "friendly reminder" in en_hist[0]["message"].lower()
    finally:
        app_main.app.dependency_overrides.clear()
        engine.dispose()
