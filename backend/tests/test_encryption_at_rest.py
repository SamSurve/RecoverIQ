"""Tests for Module 9A field-level PII encryption at rest, blind index, and key rotation."""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cryptography.fernet import Fernet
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
from app.core.encryption import (  # noqa: E402
    ENC_PREFIX,
    EncryptionError,
    compute_phone_hash,
    decrypt_value,
    encrypt_value,
)
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from migrate_encrypt_pii import migrate_borrower_pii  # noqa: E402

SAMPLE_CSV_PATH = BACKEND_DIR / "seed" / "sample_cases.csv"
TEST_SECRET = "test-secret-key-for-recoveriq-encryption"


def test_settings_refuses_missing_production_keys_and_placeholders() -> None:
    with pytest.raises(ValueError, match="FIELD_ENCRYPTION_KEY"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key=TEST_SECRET,
            gateway_webhook_secret="prod-webhook-secret-123456",
            field_encryption_key="",
            blind_index_key="a" * 32,
        )

    with pytest.raises(ValueError, match="BLIND_INDEX_KEY"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key=TEST_SECRET,
            gateway_webhook_secret="prod-webhook-secret-123456",
            field_encryption_key=Fernet.generate_key().decode(),
            blind_index_key="",
        )

    with pytest.raises(ValueError, match="placeholder"):
        Settings(
            _env_file=None,
            environment="development",
            secret_key=TEST_SECRET,
            field_encryption_key="replace-with-fernet-key",
            blind_index_key="a" * 32,
        )


def test_raw_sqlite_stores_ciphertext_and_intake_dedup_via_phone_hash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key1 = Fernet.generate_key().decode()
    blind_key = "0123456789abcdef" * 4
    settings = Settings(
        _env_file=None,
        environment="test",
        secret_key=TEST_SECRET,
        gateway_webhook_secret="test-webhook-secret-123456",
        field_encryption_key=key1,
        blind_index_key=blind_key,
    )
    get_settings.cache_clear()
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", key1)
    monkeypatch.setenv("BLIND_INDEX_KEY", blind_key)
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET)
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    db_file = tmp_path / "enc_test.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as session:
        l2 = User(
            username="l2manager",
            password_hash=hash_password("Pass123!"),
            full_name="L2 Manager",
            role=UserRole.L2_MANAGER,
        )
        session.add(l2)
        session.commit()
        l2_token = create_access_token(user_id=l2.id, role=l2.role, settings=settings)

    def _override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app_main.app.dependency_overrides[get_db] = _override_db
    app_main.app.dependency_overrides[get_settings] = lambda: settings

    try:
        with TestClient(app_main.app) as client:
            headers = {"Authorization": f"Bearer {l2_token}"}
            resp1 = client.post(
                "/cases/intake?auto_route=true",
                headers=headers,
                files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
            )
            assert resp1.status_code == 200
            assert resp1.json()["created"] == 12

            # Re-upload -> phone_hash blind index finds existing borrowers and deduplicates cleanly.
            resp2 = client.post(
                "/cases/intake?auto_route=false",
                headers=headers,
                files={"file": ("sample_cases.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
            )
            assert resp2.status_code == 200
            assert resp2.json()["created"] == 0
            assert resp2.json()["updated"] == 12
            assert resp2.json()["duplicates_blocked"] == 12

            # Nudges & payment link still find the right phone internally.
            with SessionLocal() as session:
                sneha = (
                    session.query(Case)
                    .join(LoanAccount, Case.account_id == LoanAccount.id)
                    .filter(LoanAccount.account_number == "DEMO-ACC-0002")
                    .one()
                )
                sneha_id = sneha.id

            daytime_ist = (
                datetime.now(ZoneInfo("Asia/Kolkata"))
                .replace(hour=10, minute=0, second=0, microsecond=0)
                .isoformat()
            )
            nudge = client.post(
                f"/cases/{sneha_id}/nudges",
                headers=headers,
                json={"channel": "WHATSAPP", "at": daytime_ist},
            )
            assert nudge.status_code == 200
            assert nudge.json()["status"] == "SENT"
            payment_link = nudge.json()["payment_link"]
            token = payment_link["token"]
            pay_preview = client.get(f"/pay/{token}")
            assert pay_preview.status_code == 200
            assert pay_preview.json()["first_name"] == "Sneha"
    finally:
        app_main.app.dependency_overrides.clear()
        get_settings.cache_clear()

    # Raw SQL (without ORM TypeDecorator) must show ciphertext, not plaintext PII.
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT full_name, phone, phone_hash, email, address FROM borrowers")
            ).fetchall()
        assert len(rows) == 12
        for full_name, raw_phone, phone_hash, raw_email, raw_address in rows:
            assert full_name  # kept in plaintext for search
            assert raw_phone.startswith(ENC_PREFIX)
            assert "9876543210" not in raw_phone
            assert phone_hash and len(phone_hash) == 64
            if raw_email is not None:
                assert raw_email.startswith(ENC_PREFIX)
                assert "@" not in raw_email
            if raw_address is not None:
                assert raw_address.startswith(ENC_PREFIX)
                assert "Sadashiv" not in raw_address
    finally:
        engine.dispose()


def test_wrong_key_fails_safely_and_migration_is_idempotent_with_rotation(tmp_path: Path) -> None:
    key_old = Fernet.generate_key().decode()
    key_new = Fernet.generate_key().decode()
    wrong_key = Fernet.generate_key().decode()
    blind_key = "f" * 64

    old_settings = Settings(
        _env_file=None,
        environment="test",
        secret_key=TEST_SECRET,
        field_encryption_key=key_old,
        blind_index_key=blind_key,
    )
    wrong_settings = Settings(
        _env_file=None,
        environment="test",
        secret_key=TEST_SECRET,
        field_encryption_key=wrong_key,
        blind_index_key=blind_key,
    )
    rotated_settings = Settings(
        _env_file=None,
        environment="test",
        secret_key=TEST_SECRET,
        field_encryption_key=f"{key_new},{key_old}",
        blind_index_key=blind_key,
    )

    ciphertext = encrypt_value("9876543210", settings=old_settings)
    assert ciphertext and ciphertext.startswith(ENC_PREFIX)
    assert decrypt_value(ciphertext, settings=old_settings) == "9876543210"
    with pytest.raises(EncryptionError, match="FIELD_ENCRYPTION_KEY"):
        decrypt_value(ciphertext, settings=wrong_settings)

    # Create legacy unencrypted borrower row directly via SQL, then run migration twice.
    db_file = tmp_path / "migrate_test.db"
    engine = create_test_engine(db_file)
    init_db(engine)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO borrowers (full_name, phone, email, address, city, state, pin_code, preferred_language, do_not_contact) "
                    "VALUES ('Legacy User', '9876543210', 'legacy@demo.invalid', '10 Main St', 'Pune', 'MH', '411030', 'en', FALSE)"
                )
            )

        dry = migrate_borrower_pii(engine, old_settings, dry_run=True)
        assert dry == {"scanned": 1, "encrypted": 1, "rotated": 0, "already_encrypted": 0}

        first = migrate_borrower_pii(engine, old_settings, dry_run=False)
        assert first == {"scanned": 1, "encrypted": 1, "rotated": 0, "already_encrypted": 0}

        second = migrate_borrower_pii(engine, old_settings, dry_run=False)
        assert second == {"scanned": 1, "encrypted": 0, "rotated": 0, "already_encrypted": 1}

        # Rotate from key_old -> key_new using MultiFernet (new,old) then verify key_new alone decrypts it.
        rot = migrate_borrower_pii(engine, rotated_settings, dry_run=False, rotate=True)
        assert rot == {"scanned": 1, "encrypted": 0, "rotated": 1, "already_encrypted": 0}

        new_only_settings = Settings(
            _env_file=None,
            environment="test",
            secret_key=TEST_SECRET,
            field_encryption_key=key_new,
            blind_index_key=blind_key,
        )
        with engine.connect() as conn:
            row = conn.execute(text("SELECT phone, phone_hash FROM borrowers")).one()
            assert decrypt_value(row[0], settings=new_only_settings) == "9876543210"
            assert row[1] == compute_phone_hash("9876543210", settings=new_only_settings)
    finally:
        engine.dispose()
