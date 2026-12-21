"""Tests for safe demo reset and checkpoint scripts (always on temporary SQLite DBs)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from app.core.config import get_settings
from app.models.cases import Case
from app.models.engagement import Payment, Promise
from app.models.enums import CaseChannel, CaseStatus, ContactStatus, PromiseStatus
from app.models.users import LoanAccount, User
from demo_reset import reset_demo_database, validate_pg_schema
from demo_step_ramesh_break_promise import run_ramesh_break_promise
from demo_step_sneha_nudge import run_sneha_nudge


def test_demo_reset_builds_clean_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("DEMO_SEED_PASSWORD", "ThrowawayPass!123")
    get_settings.cache_clear()

    db_file = tmp_path / "clean_demo.db"
    summary = reset_demo_database(target=str(db_file))

    assert db_file.exists()
    assert summary["backend"] == "sqlite"
    assert summary["backup_path"] is None
    assert summary["total_users"] == 6
    assert summary["total_cases"] >= 50
    assert summary["shifts"] == 3
    assert summary["pings"] >= 7
    assert set(summary["notes_by_language"].keys()) >= {"en", "hi", "mr"}
    assert summary["learning_decided_cases"] >= summary["learning_min_cases"]

    eng = create_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        with Session(eng) as session:
            agent1 = session.query(User).filter_by(username="agent1").one()
            ramesh = (
                session.query(Case)
                .join(LoanAccount, Case.account_id == LoanAccount.id)
                .filter(LoanAccount.account_number == "DEMO-ACC-0001")
                .one()
            )
            assert ramesh.channel == CaseChannel.FIELD
            assert ramesh.assigned_agent_id == agent1.id
            assert ramesh.status == CaseStatus.ASSIGNED
            assert (
                session.query(Promise)
                .filter_by(case_id=ramesh.id, status=PromiseStatus.OPEN)
                .count()
                == 0
            )

            sneha = (
                session.query(Case)
                .join(LoanAccount, Case.account_id == LoanAccount.id)
                .filter(LoanAccount.account_number == "DEMO-ACC-0002")
                .one()
            )
            assert sneha.channel == CaseChannel.DIGITAL
            assert sneha.assigned_agent_id is None
            assert sneha.status == CaseStatus.NEW
            assert session.query(Payment).filter_by(case_id=sneha.id).count() == 0
    finally:
        eng.dispose()


def test_demo_reset_refuses_existing_data_without_force_and_backs_up_with_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DEMO_SEED_PASSWORD", "ThrowawayPass!123")
    get_settings.cache_clear()

    db_file = tmp_path / "existing_demo.db"
    backup_dir = tmp_path / "backups"
    reset_demo_database(target=str(db_file))

    with pytest.raises(FileExistsError):
        reset_demo_database(target=str(db_file), force=False)

    rebuilt = reset_demo_database(target=str(db_file), force=True, backup_dir=backup_dir)
    assert rebuilt["backup_path"] is not None
    assert Path(rebuilt["backup_path"]).exists()
    assert Path(rebuilt["backup_path"]).parent == backup_dir.resolve()


@pytest.mark.parametrize(
    "script_name",
    [
        "demo_reset.py",
        "demo_step_ramesh_break_promise.py",
        "demo_step_sneha_nudge.py",
    ],
)
def test_demo_scripts_refuse_production(tmp_path: Path, script_name: str) -> None:
    env = {
        "PATH": "",
        "ENVIRONMENT": "production",
        "SYSTEMROOT": r"C:\Windows",
    }
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script_name), "--target", str(tmp_path / "prod.db")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "production" in (proc.stderr + proc.stdout).lower()
    assert not (tmp_path / "prod.db").exists()


def test_validate_pg_schema_rejects_public_and_bad_names() -> None:
    for bad in ("", "public", "pg_catalog", "information_schema", "pg_temp_1", "bad-name", "1abc"):
        with pytest.raises(ValueError):
            validate_pg_schema(bad)
    assert validate_pg_schema("demo_run_1") == "demo_run_1"


def test_demo_reset_cli_does_not_print_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret_pw = "SuperUniqueDemoPass#987"
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DEMO_SEED_PASSWORD", secret_pw)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "demo_reset.py"), "--target", str(tmp_path / "cli_demo.db")],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert secret_pw not in proc.stdout
    assert secret_pw not in proc.stderr
    assert "agent1" in proc.stdout
    assert "l2manager" in proc.stdout


def test_checkpoint_scripts_advance_ramesh_and_sneha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DEMO_SEED_PASSWORD", "ThrowawayPass!123")
    get_settings.cache_clear()

    db_file = tmp_path / "checkpoint_demo.db"
    reset_demo_database(target=str(db_file))

    ramesh_res = run_ramesh_break_promise(target=str(db_file))
    assert ramesh_res["promise_created"] is True
    assert ramesh_res["broken_count"] == 1
    assert ramesh_res["score_after"] >= ramesh_res["score_before"]
    assert ramesh_res["broken_promises_total"] == 2
    assert ramesh_res["case_status"] not in ("PAID", "CLOSED")
    assert ramesh_res["next_action"] == "ESCALATED_TO_MANAGER"

    # Second run is idempotent on broken promises count.
    ramesh_res_2 = run_ramesh_break_promise(target=str(db_file))
    assert ramesh_res_2["broken_count"] == 0

    sneha_res = run_sneha_nudge(target=str(db_file))
    assert sneha_res["blocked_status"] == ContactStatus.BLOCKED_QUIET_HOURS.value
    assert sneha_res["sent_status"] == ContactStatus.SENT.value
    assert sneha_res["is_mock"] is True
    assert "/pay/" in (sneha_res["payment_url"] or "")
