"""Tests for Module 9B rate limiting, security headers, production secret checks, and demo outcome seed."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.core.database import create_engine_for_url, get_db, init_db  # noqa: E402
from app.core.rate_limit import extract_client_ip, reset_rate_limiter  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.governance import ScoringSuggestion  # noqa: E402
from app.models.users import LoanAccount, User  # noqa: E402
from app.services.learning import compute_outcome_analytics, run_learning_suggestions  # noqa: E402
from seed.demo_outcomes import cleanup_demo_outcomes, main as demo_outcomes_main, seed_demo_outcomes  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

TEST_SECRET = "test-secret-key-for-recoveriq-module9b-hardening-9876"
TEST_PASSWORD = "TestPassword@123"


def _make_request(headers: dict[str, str], client_host: str = "10.0.0.5") -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/auth/login",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (client_host, 50000),
    }
    return Request(scope)


def test_proxy_aware_client_ip_blocks_spoofed_xff() -> None:
    """When trust_proxy_headers=False X-Forwarded-For is ignored; when True it reads right-to-left."""
    untrusted = Settings(_env_file=None, secret_key=TEST_SECRET, trust_proxy_headers=False)
    req = _make_request({"X-Forwarded-For": "1.2.3.4, 198.51.100.9"}, client_host="10.0.0.5")
    assert extract_client_ip(req, untrusted) == "10.0.0.5"

    trusted_one = Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        trust_proxy_headers=True,
        trusted_proxy_count=1,
    )
    assert extract_client_ip(req, trusted_one) == "198.51.100.9"

    trusted_two = Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        trust_proxy_headers=True,
        trusted_proxy_count=2,
    )
    assert extract_client_ip(req, trusted_two) == "1.2.3.4"


def test_production_secret_validation_refuses_weak_and_reused_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Production refuses short, repeated, known-weak, or reused secrets and fails fast at startup."""
    valid_fernet = Fernet.generate_key().decode("ascii")
    valid_secret = "Pr0d-Strong-Secret-Value-Alpha-987654321"
    valid_webhook = "Pr0d-Strong-Webhook-Value-Beta-123456789"
    valid_blind = "Pr0d-Strong-Blind-Index-Gamma-456789012"

    ok = Settings(
        _env_file=None,
        environment="production",
        secret_key=valid_secret,
        gateway_webhook_secret=valid_webhook,
        field_encryption_key=valid_fernet,
        blind_index_key=valid_blind,
    )
    assert ok.is_production is True

    # Too short (<32)
    with pytest.raises(ValidationError, match="32"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key="ShortStrong!987654",
            gateway_webhook_secret=valid_webhook,
            field_encryption_key=valid_fernet,
            blind_index_key=valid_blind,
        )

    # Low entropy repeated char
    with pytest.raises(ValidationError, match="too weak"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key="a" * 40,
            gateway_webhook_secret=valid_webhook,
            field_encryption_key=valid_fernet,
            blind_index_key=valid_blind,
        )

    # Reused key across SECRET_KEY and GATEWAY_WEBHOOK_SECRET
    with pytest.raises(ValidationError, match="must differ"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key=valid_secret,
            gateway_webhook_secret=valid_secret,
            field_encryption_key=valid_fernet,
            blind_index_key=valid_blind,
        )

    # Lifespan fails fast in production when get_settings() fails.
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setattr(app_main, "get_settings", lambda: (_ for _ in ()).throw(ValueError("bad prod secret")))

    async def _run() -> None:
        async with app_main.app.router.lifespan_context(app_main.app):
            pass

    with pytest.raises(ValueError, match="bad prod secret"):
        asyncio.run(_run())


def test_security_headers_and_login_rate_limiting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API responses set security headers + no-store on auth JSON and enforce 429 + Retry-After."""
    db_file = tmp_path / "hardening.db"
    engine = create_engine_for_url(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        seed_users(session, password=TEST_PASSWORD)

    low_limit_settings = Settings(
        _env_file=None,
        secret_key=TEST_SECRET,
        environment="test",
        login_rate_limit_per_minute=2,
        trust_proxy_headers=True,
        trusted_proxy_count=1,
    )
    monkeypatch.setattr(app_main, "init_db", lambda: None)

    def _override_db():
        with factory() as session:
            yield session

    app_main.app.dependency_overrides[get_db] = _override_db
    app_main.app.dependency_overrides[get_settings] = lambda: low_limit_settings
    reset_rate_limiter()

    try:
        with TestClient(app_main.app) as client:
            r1 = client.post(
                "/auth/login",
                json={"username": "agent1", "password": TEST_PASSWORD},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )
            assert r1.status_code == 200
            assert r1.headers.get("x-content-type-options") == "nosniff"
            assert r1.headers.get("x-frame-options") == "DENY"
            assert r1.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
            assert "no-store" in r1.headers.get("cache-control", "")

            token = r1.json()["access_token"]
            me_resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert me_resp.status_code == 200
            assert "no-store" in me_resp.headers.get("cache-control", "")

            # Second login from same IP allowed; third blocked with 429 + Retry-After.
            r2 = client.post(
                "/auth/login",
                json={"username": "agent1", "password": TEST_PASSWORD},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )
            assert r2.status_code == 200
            r3 = client.post(
                "/auth/login",
                json={"username": "agent1", "password": TEST_PASSWORD},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )
            assert r3.status_code == 429
            assert int(r3.headers.get("retry-after", "0")) >= 1

            # Different client IP behind proxy gets its own bucket.
            r_other = client.post(
                "/auth/login",
                json={"username": "agent1", "password": TEST_PASSWORD},
                headers={"X-Forwarded-For": "203.0.113.20"},
            )
            assert r_other.status_code == 200

            # Rate limit also applies to sensitive public pay endpoints.
            for _ in range(20):
                client.post("/pay/nonexistent-token/opt-out", headers={"X-Forwarded-For": "203.0.113.55"})
            pay_rl = client.post("/pay/nonexistent-token/opt-out", headers={"X-Forwarded-For": "203.0.113.55"})
            assert pay_rl.status_code == 429
    finally:
        app_main.app.dependency_overrides.clear()
        engine.dispose()


def test_demo_outcomes_seed_is_idempotent_populates_all_outcomes_and_cleans_up(
    tmp_path: Path,
) -> None:
    """demo_outcomes.py creates 26 DEMO-M9B-* cases across all 7 outcomes and cleans up cleanly."""
    db_file = tmp_path / "demo_outcomes.db"
    engine = create_engine_for_url(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with factory() as session:
        seed_users(session, password=TEST_PASSWORD)
        s1 = seed_demo_outcomes(session)
        assert s1["created_cases"] == 26
        # Idempotent re-run creates zero duplicates.
        s2 = seed_demo_outcomes(session)
        assert s2["created_cases"] == 0
        assert session.query(LoanAccount).filter(LoanAccount.account_number.like("DEMO-M9B-%")).count() == 26

        analytics = compute_outcome_analytics(session)
        assert analytics["enough_data"] is True
        assert analytics["decided_cases"] == 24
        for outcome_key in (
            "PAID_IN_FULL",
            "PARTIAL_PAID",
            "PROMISE_KEPT",
            "PROMISE_BROKEN",
            "NO_CONTACT",
            "DISPUTED",
            "STILL_OPEN",
        ):
            assert analytics["overall_counts"][outcome_key] >= 1, f"Missing demo outcome {outcome_key}"

        exec_user = session.query(User).filter_by(username="exec").one()
        run_res = run_learning_suggestions(session, actor=exec_user)
        assert run_res["created_count"] >= 1
        assert session.query(ScoringSuggestion).count() >= 1

        # Cleanup removes only DEMO-M9B-* rows and pending suggestions.
        cleanup = cleanup_demo_outcomes(session)
        assert cleanup["removed_cases"] == 26
        assert session.query(Case).count() == 0
        assert session.query(ScoringSuggestion).count() == 0

    engine.dispose()


def test_demo_outcomes_cli_refuses_production(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """demo_outcomes.py exits non-zero when ENVIRONMENT=production."""
    prod_settings = Settings(
        _env_file=None,
        environment="production",
        secret_key="Pr0d-Strong-Secret-Value-Alpha-987654321",
        gateway_webhook_secret="Pr0d-Strong-Webhook-Value-Beta-123456789",
        field_encryption_key=Fernet.generate_key().decode("ascii"),
        blind_index_key="Pr0d-Strong-Blind-Index-Gamma-456789012",
    )
    import seed.demo_outcomes as demo_mod

    monkeypatch.setattr(demo_mod, "get_settings", lambda: prod_settings)
    monkeypatch.setattr(sys, "argv", ["demo_outcomes.py"])
    with pytest.raises(SystemExit) as exc_info:
        demo_outcomes_main()
    assert exc_info.value.code == 1
    assert "Refusing to run demo_outcomes.py" in capsys.readouterr().err
