"""Module P tests: migrations, Redis limiter/locks/cache, audit concurrency, org scoping, scripts."""

from __future__ import annotations

import concurrent.futures
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from app import main as app_main  # noqa: E402
from app.core.cache import get_public_json, set_public_json  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.core.database import get_db, init_db, normalize_database_url  # noqa: E402
from app.core.encryption import ENC_PREFIX, compute_phone_hash  # noqa: E402
from app.core.locks import acquire_job_lock  # noqa: E402
from app.core.rate_limit import enforce_rate_limit, reset_rate_limiter  # noqa: E402
from app.core.redis_client import reset_redis_client, set_redis_client_for_tests  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.governance import AuditLog  # noqa: E402
from app.models.users import Borrower, User  # noqa: E402
from app.services.audit import log_action, verify_audit_chain  # noqa: E402
from scripts.create_user import create_user, validate_strong_password  # noqa: E402
from scripts.disable_demo_users import DEMO_USERNAMES, disable_demo_users  # noqa: E402
from tests.db_helper import create_test_engine, is_postgres_test_env  # noqa: E402

TEST_SECRET = "module-p-test-secret-key-0123456789abcdef"


class _FakeRedis:
    """Minimal thread-safe fake Redis supporting sorted-set Lua rate limiting, NX locks, and KV."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.zsets: dict[str, dict[str, float]] = {}

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        return self.kv.get(key)

    def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.kv:
            return False
        self.kv[key] = str(value)
        return True

    def delete(self, key: str) -> int:
        return 1 if self.kv.pop(key, None) is not None else 0

    def eval(self, script: str, numkeys: int, *args):
        key = str(args[0])
        if "ZREMRANGEBYSCORE" in script:
            now_ms, window_ms, limit, member = int(args[1]), int(args[2]), int(args[3]), str(args[4])
            cutoff = now_ms - window_ms
            bucket = self.zsets.setdefault(key, {})
            for m in [k for k, score in bucket.items() if score <= cutoff]:
                bucket.pop(m, None)
            if len(bucket) >= limit:
                oldest_score = min(bucket.values())
                retry_ms = max(1, int((oldest_score + window_ms) - now_ms))
                return [0, retry_ms]
            bucket[member] = float(now_ms)
            return [1, 0]
        if 'redis.call("GET", KEYS[1]) == ARGV[1]' in script:
            token = str(args[1])
            if self.kv.get(key) == token:
                self.kv.pop(key, None)
                return 1
            return 0
        raise NotImplementedError("Unsupported Lua script in _FakeRedis")


class _BrokenRedis:
    def eval(self, *_args, **_kwargs):
        raise ConnectionError("Redis unavailable")

    def ping(self):
        raise ConnectionError("Redis unavailable")


def _alembic_cfg(engine) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("path_separator", "os")
    return cfg


def test_normalize_database_url_maps_postgres_to_psycopg() -> None:
    assert normalize_database_url("postgres://u:p@host:5432/db").startswith("postgresql+psycopg://")
    assert normalize_database_url("postgresql://u:p@host:5432/db").startswith("postgresql+psycopg://")
    assert normalize_database_url("sqlite:///foo.db") == "sqlite:///foo.db"


def test_alembic_upgrade_downgrade_and_stamp_preserve_encrypted_pii(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fernet_key = Fernet.generate_key().decode()
    blind_key = "a" * 64
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET)
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", fernet_key)
    monkeypatch.setenv("BLIND_INDEX_KEY", blind_key)
    get_settings.cache_clear()

    engine = create_test_engine(tmp_path / "alembic_modp.db")
    try:
        cfg = _alembic_cfg(engine)
        with engine.connect() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")

        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert "borrowers" in tables
        assert "cases" in tables
        assert "audit_logs" in tables
        assert "branch" in {c["name"] for c in inspector.get_columns("users")}
        assert "portfolio_code" in {c["name"] for c in inspector.get_columns("cases")}

        # Insert an encrypted borrower before testing downgrade 0001 -> upgrade head.
        with Session(bind=engine) as session:
            b = Borrower(
                full_name="Migration Check",
                phone="9876543210",
                email="mig@demo.invalid",
                address="42 MG Road",
                city="Pune",
                state="Maharashtra",
                pin_code="411030",
                preferred_language="en",
            )
            session.add(b)
            session.commit()
            expected_hash = compute_phone_hash("9876543210")

        with engine.connect() as conn:
            raw_before = conn.execute(text("SELECT phone, phone_hash FROM borrowers")).one()
            assert raw_before[0].startswith(ENC_PREFIX)
            assert raw_before[1] == expected_hash

        # Downgrade one step (removes org columns) and re-upgrade head; encrypted row must survive intact.
        with engine.connect() as conn:
            cfg.attributes["connection"] = conn
            command.downgrade(cfg, "0001_initial_schema")
        assert "portfolio_code" not in {c["name"] for c in inspect(engine).get_columns("cases")}

        with engine.connect() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        assert "portfolio_code" in {c["name"] for c in inspect(engine).get_columns("cases")}

        with engine.connect() as conn:
            raw_after = conn.execute(text("SELECT phone, phone_hash FROM borrowers")).one()
            assert raw_after == raw_before
    finally:
        engine.dispose()
        get_settings.cache_clear()


def test_redis_rate_limiter_enforces_limit_and_falls_back_when_down() -> None:
    fake = _FakeRedis()
    set_redis_client_for_tests(fake)
    try:
        now = 1_700_000_000.0
        enforce_rate_limit(key="test:rl", limit=2, window_seconds=60, now=now)
        enforce_rate_limit(key="test:rl", limit=2, window_seconds=60, now=now + 1)
        with pytest.raises(HTTPException) as exc_info:
            enforce_rate_limit(key="test:rl", limit=2, window_seconds=60, now=now + 2)
        assert exc_info.value.status_code == 429
        assert "Retry-After" in exc_info.value.headers

        # After window expires, caller is allowed again.
        enforce_rate_limit(key="test:rl", limit=2, window_seconds=60, now=now + 65)

        # When Redis fails, gracefully falls back to in-memory limiter instead of 500ing.
        reset_rate_limiter()
        set_redis_client_for_tests(_BrokenRedis())
        enforce_rate_limit(key="test:fallback", limit=1, window_seconds=60, now=now)
        with pytest.raises(HTTPException) as fb_exc:
            enforce_rate_limit(key="test:fallback", limit=1, window_seconds=60, now=now + 1)
        assert fb_exc.value.status_code == 429
    finally:
        reset_redis_client()
        reset_rate_limiter()


def test_job_lock_and_public_cache_with_redis() -> None:
    fake = _FakeRedis()
    set_redis_client_for_tests(fake)
    try:
        with acquire_job_lock("test_job", ttl_seconds=30) as first_ok:
            assert first_ok is True
            with acquire_job_lock("test_job", ttl_seconds=30) as second_ok:
                assert second_ok is False
        # Released after exit -> reacquirable.
        with acquire_job_lock("test_job", ttl_seconds=30) as third_ok:
            assert third_ok is True

        set_public_json("pin_test", {"411030": [18.51, 73.85]}, ttl_seconds=120)
        assert get_public_json("pin_test") == {"411030": [18.51, 73.85]}
    finally:
        reset_redis_client()


def test_concurrent_audit_log_appends_preserve_hash_chain(tmp_path: Path) -> None:
    engine = create_test_engine(tmp_path / "audit_concurrency.db")
    init_db(engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    total_events = 24

    def _append_one(idx: int) -> None:
        with SessionMaker() as session:
            log_action(
                session,
                action="CONCURRENT_TEST_EVENT",
                entity_type="TEST",
                entity_id=str(idx),
                actor_role="AGENT",
                details={"seq": idx},
            )
            session.commit()

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(_append_one, i) for i in range(total_events)]
            for fut in concurrent.futures.as_completed(futs):
                fut.result()

        with SessionMaker() as session:
            assert session.query(AuditLog).count() == total_events
            ok, broken_id = verify_audit_chain(session)
            assert ok is True, f"Audit hash chain broke at row {broken_id}"
    finally:
        engine.dispose()


def test_org_fields_csv_intake_scoping_and_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET)
    get_settings.cache_clear()

    engine = create_test_engine(tmp_path / "org_scope.db")
    init_db(engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    pw = "StrongPass!2026"
    with SessionMaker() as session:
        exec_user = create_user(
            session,
            username="exec_org",
            full_name="Exec Org",
            role=UserRole.EXECUTIVE,
            password=pw,
        )
        pune_mgr = create_user(
            session,
            username="mgr_pune",
            full_name="Pune Manager",
            role=UserRole.L2_MANAGER,
            password=pw,
            manager_username=exec_user.username,
            branch="Pune-Main",
            region="West",
        )
        mumbai_mgr = create_user(
            session,
            username="mgr_mumbai",
            full_name="Mumbai Manager",
            role=UserRole.L2_MANAGER,
            password=pw,
            manager_username=exec_user.username,
            branch="Mumbai-Main",
            region="West",
        )
        assert pune_mgr.branch == "Pune-Main"
        assert mumbai_mgr.branch == "Mumbai-Main"

    def _override_db():
        db = SessionMaker()
        try:
            yield db
        finally:
            db.close()

    app_main.app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app_main.app) as client:
            # Health & readiness probes
            assert client.get("/health").status_code == 200
            ready = client.get("/ready")
            assert ready.status_code == 200

            exec_tok = client.post(
                "/auth/login", json={"username": "exec_org", "password": pw}
            ).json()["access_token"]
            pune_tok = client.post(
                "/auth/login", json={"username": "mgr_pune", "password": pw}
            ).json()["access_token"]

            csv_bytes = (
                "account_number,full_name,phone,email,address,city,state,pin_code,"
                "preferred_language,loan_amount,emi_amount,overdue_amount,missed_emis,dpd,"
                "last_payment_date,broken_promises,branch,region,portfolio_code\n"
                "ORG-PUNE-1,Asha Pune,9800000001,a@demo.invalid,1 Rd,Pune,MH,411030,en,"
                "50000,5000,10000,2,45,2026-10-01,0,Pune-Main,West,PL-2026\n"
                "ORG-MUM-1,Vikram Mumbai,9800000002,v@demo.invalid,2 Rd,Mumbai,MH,400001,en,"
                "80000,8000,16000,3,70,2026-09-01,1,Mumbai-Main,West,HL-2026\n"
            ).encode("utf-8")

            resp = client.post(
                "/cases/intake",
                headers={"Authorization": f"Bearer {exec_tok}"},
                files={"file": ("org.csv", csv_bytes, "text/csv")},
            )
            assert resp.status_code == 200
            assert resp.json()["created"] == 2

            # Executive sees both and can filter by branch and portfolio_code.
            all_cases = client.get(
                "/cases", headers={"Authorization": f"Bearer {exec_tok}"}
            ).json()
            assert all_cases["total"] == 2

            hl_only = client.get(
                "/cases?portfolio_code=HL-2026",
                headers={"Authorization": f"Bearer {exec_tok}"},
            ).json()
            assert hl_only["total"] == 1
            assert hl_only["items"][0]["portfolio_code"] == "HL-2026"

            # Pune manager ONLY sees Pune-Main cases (and receives 403 on Mumbai-Main case detail).
            pune_cases = client.get(
                "/cases", headers={"Authorization": f"Bearer {pune_tok}"}
            ).json()
            assert pune_cases["total"] == 1
            assert pune_cases["items"][0]["branch"] == "Pune-Main"

            mumbai_case_id = hl_only["items"][0]["id"]
            assert (
                client.get(
                    f"/cases/{mumbai_case_id}",
                    headers={"Authorization": f"Bearer {pune_tok}"},
                ).status_code
                == 403
            )

            # Dashboard summary reflects org filter and manager scoping.
            exec_hl_sum = client.get(
                "/dashboard/summary?portfolio_code=HL-2026",
                headers={"Authorization": f"Bearer {exec_tok}"},
            ).json()
            assert exec_hl_sum["total_cases"] == 1

            pune_sum = client.get(
                "/dashboard/summary",
                headers={"Authorization": f"Bearer {pune_tok}"},
            ).json()
            assert pune_sum["total_cases"] == 1

            pune_age = client.get(
                "/dashboard/ageing",
                headers={"Authorization": f"Bearer {pune_tok}"},
            ).json()
            assert pune_age["total_cases"] == 1
    finally:
        app_main.app.dependency_overrides.clear()
        engine.dispose()
        get_settings.cache_clear()


def test_create_user_validation_and_disable_demo_users(tmp_path: Path) -> None:
    assert validate_strong_password("Demo@123") is not None
    assert validate_strong_password("short") is not None
    assert validate_strong_password("ValidStrong!123") is None

    engine = create_test_engine(tmp_path / "scripts_test.db")
    init_db(engine)
    try:
        with Session(bind=engine) as session:
            # Seed demo users directly (fast hash rounds).
            for uname in DEMO_USERNAMES:
                session.add(
                    User(
                        username=uname,
                        password_hash=hash_password("TempDemo!999", iterations=1000),
                        full_name=f"Demo {uname}",
                        role=UserRole.AGENT,
                        pin_codes=[],
                        is_active=True,
                    )
                )
            session.commit()

            with pytest.raises(ValueError):
                create_user(
                    session,
                    username="weak",
                    full_name="Weak",
                    role=UserRole.AGENT,
                    password="Demo@123",
                )

            real = create_user(
                session,
                username="real.officer",
                full_name="Real Officer",
                role=UserRole.L1_MANAGER,
                password="RealStrongPassword!2026",
                branch="HQ",
                region="National",
            )
            assert real.is_active is True

            dry = disable_demo_users(session, dry_run=True)
            assert all(v == "would_disable" for v in dry.values())

            res = disable_demo_users(session, dry_run=False)
            assert all(v == "disabled" for v in res.values())

            res2 = disable_demo_users(session, dry_run=False)
            assert all(v == "already_disabled" for v in res2.values())

            # Real user stays active!
            session.refresh(real)
            assert real.is_active is True
    finally:
        engine.dispose()


def test_seed_demo_refuses_production() -> None:
    env = os.environ.copy()
    env["ENVIRONMENT"] = "production"
    env["SEED_DEMO_DATA"] = "true"
    proc = subprocess.run(
        [sys.executable, str(BACKEND_DIR / "seed" / "seed_demo.py")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "production" in (proc.stderr + proc.stdout).lower()
