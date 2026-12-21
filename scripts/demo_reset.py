"""Safe one-command DEMO-ONLY database builder for RecoverIQ (SQLite file or PostgreSQL schema).

Never defaults to backend/recoveriq.db. Requires an explicit --target (SQLite path)
or --database-url (SQLite/PostgreSQL URL, with --schema for PostgreSQL).
Refuses ENVIRONMENT=production and refuses overwriting existing data without --force
(and creates a backup before overwriting). Never prints passwords, keys, or secrets.
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values, load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
ENV_FILE = PROJECT_ROOT / ".env"
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
DEMO_CSV_PATH = BACKEND_DIR / "seed" / "demo_cases_50.csv"

for _p in (PROJECT_ROOT, BACKEND_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_SCHEMA_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_FORBIDDEN_PG_SCHEMAS = frozenset({"public", "pg_catalog", "information_schema", "pg_toast"})


def resolve_environment_name() -> str:
    """Read ENVIRONMENT / APP_ENV from process env first, then .env (without printing values)."""
    for key in ("ENVIRONMENT", "APP_ENV"):
        val = os.getenv(key)
        if val and val.strip():
            return val.strip().lower()
    if ENV_FILE.exists():
        values = dotenv_values(ENV_FILE)
        for key in ("ENVIRONMENT", "APP_ENV"):
            val = values.get(key)
            if val and str(val).strip():
                return str(val).strip().lower()
    return "development"


def refuse_if_production() -> None:
    """Abort if ENVIRONMENT/APP_ENV resolves to production or prod."""
    env_name = resolve_environment_name()
    if env_name in ("production", "prod"):
        print("ERROR: Refusing to run demo script when ENVIRONMENT=production.", file=sys.stderr)
        raise SystemExit(1)


def ensure_runtime_env() -> bool:
    """Load root .env without overriding or printing values; fill ephemeral dev keys if unset.

    Returns True if ephemeral keys had to be generated (so the caller can print a plain notice).
    """
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)
    generated_ephemeral = False
    if not (os.getenv("SECRET_KEY") or "").strip():
        os.environ["SECRET_KEY"] = secrets.token_hex(32)
        generated_ephemeral = True
    if not (os.getenv("GATEWAY_WEBHOOK_SECRET") or "").strip():
        os.environ["GATEWAY_WEBHOOK_SECRET"] = secrets.token_hex(24)
        generated_ephemeral = True
    return generated_ephemeral


def validate_pg_schema(schema: str) -> str:
    """Validate PostgreSQL schema identifier and forbid system/public schemas."""
    cleaned = (schema or "").strip().lower()
    if not cleaned:
        raise ValueError("PostgreSQL --schema is required when targeting PostgreSQL.")
    if not _SCHEMA_NAME_RE.match(cleaned):
        raise ValueError(
            "Invalid PostgreSQL schema name. Use lowercase letters, digits, and underscores only "
            "(starting with a letter or underscore, max 63 chars)."
        )
    if cleaned in _FORBIDDEN_PG_SCHEMAS or cleaned.startswith("pg_"):
        raise ValueError(
            f"Refusing to reset protected PostgreSQL schema '{cleaned}'. Choose a new demo schema name."
        )
    return cleaned


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _backup_sqlite(src_path: Path, backup_dir: Path | None) -> Path:
    dest_dir = backup_dir.resolve() if backup_dir else src_path.parent
    dest_dir.mkdir(parents=True, exist_ok=True)
    backup_path = dest_dir / f"{src_path.stem}.bak-{_utc_stamp()}.db"
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(backup_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return backup_path


def _sqlite_has_data(db_path: Path) -> bool:
    if not db_path.exists() or db_path.stat().st_size == 0:
        return False
    conn = sqlite3.connect(str(db_path))
    try:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        return len(tables) > 0
    finally:
        conn.close()


def _backup_pg_schema(database_url: str, schema: str, backup_dir: Path | None) -> Path:
    from app.core.database import normalize_database_url

    parsed = make_url(normalize_database_url(database_url))
    dest_dir = backup_dir.resolve() if backup_dir else (PROJECT_ROOT / "backups")
    dest_dir.mkdir(parents=True, exist_ok=True)
    backup_path = dest_dir / f"recoveriq-{schema}.bak-{_utc_stamp()}.sql"
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    cmd = [
        "pg_dump",
        "--no-owner",
        "--no-privileges",
        "-n",
        schema,
        "-h",
        parsed.host or "localhost",
        "-p",
        str(parsed.port or 5432),
        "-U",
        parsed.username or "postgres",
        "-d",
        parsed.database or "postgres",
        "-f",
        str(backup_path),
    ]
    subprocess.run(cmd, env=env, check=True)
    return backup_path


def _build_alembic_config(database_url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


def _create_schema_with_alembic(target_engine: Engine, database_url: str, *, pg_schema: str | None) -> None:
    cfg = _build_alembic_config(database_url)
    with target_engine.connect() as connection:
        if pg_schema:
            connection.execute(text(f'SET search_path TO "{pg_schema}"'))
            connection.commit()
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")


def _verify_and_summarize(session: Session) -> dict[str, Any]:
    from app.models.cases import Case
    from app.models.engagement import BorrowerNote, Payment, Promise
    from app.models.enums import CaseChannel, CaseStatus, PromiseStatus
    from app.models.tracking import AgentLocation, AgentShift
    from app.models.users import LoanAccount, User
    from app.services.learning import compute_outcome_analytics

    ramesh = (
        session.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .filter(LoanAccount.account_number == "DEMO-ACC-0001")
        .first()
    )
    sneha = (
        session.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .filter(LoanAccount.account_number == "DEMO-ACC-0002")
        .first()
    )
    agent1 = session.query(User).filter(User.username == "agent1").first()
    if ramesh is None or agent1 is None:
        raise RuntimeError("Demo reset verification failed: Ramesh or agent1 missing.")
    if ramesh.channel != CaseChannel.FIELD or ramesh.assigned_agent_id != agent1.id:
        raise RuntimeError(
            f"Demo reset verification failed: Ramesh expected FIELD/agent1, got "
            f"channel={ramesh.channel}, assigned_agent_id={ramesh.assigned_agent_id}."
        )
    ramesh_open_promises = (
        session.query(Promise)
        .filter(Promise.case_id == ramesh.id, Promise.status == PromiseStatus.OPEN)
        .count()
    )
    if ramesh_open_promises != 0:
        raise RuntimeError("Demo reset verification failed: Ramesh should have no open promise.")

    if sneha is None:
        raise RuntimeError("Demo reset verification failed: Sneha missing.")
    if sneha.channel != CaseChannel.DIGITAL or sneha.assigned_agent_id is not None:
        raise RuntimeError(
            f"Demo reset verification failed: Sneha expected DIGITAL/unassigned, got "
            f"channel={sneha.channel}, assigned_agent_id={sneha.assigned_agent_id}."
        )
    sneha_payments = session.query(Payment).filter(Payment.case_id == sneha.id).count()
    if sneha_payments != 0 or sneha.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        raise RuntimeError("Demo reset verification failed: Sneha should have no payment yet.")

    note_langs: dict[str, int] = {}
    for (lang,) in session.query(BorrowerNote.language).all():
        note_langs[str(lang)] = note_langs.get(str(lang), 0) + 1

    learning = compute_outcome_analytics(session)
    users = session.query(User).order_by(User.id.asc()).all()
    return {
        "total_users": len(users),
        "total_cases": session.query(Case).count(),
        "shifts": session.query(AgentShift).count(),
        "pings": session.query(AgentLocation).count(),
        "notes_total": session.query(BorrowerNote).count(),
        "notes_by_language": dict(sorted(note_langs.items())),
        "learning_decided_cases": int(learning["decided_cases"]),
        "learning_min_cases": int(learning["min_cases"]),
        "ramesh": {
            "case_id": ramesh.id,
            "status": ramesh.status.value,
            "channel": ramesh.channel.value,
            "assigned_to": agent1.username,
            "score": ramesh.risk_score,
            "open_promises": ramesh_open_promises,
        },
        "sneha": {
            "case_id": sneha.id,
            "status": sneha.status.value,
            "channel": sneha.channel.value,
            "assigned_to": None,
            "score": sneha.risk_score,
            "payments": sneha_payments,
            "preferred_language": sneha.account.borrower.preferred_language,
        },
        "logins": [
            {
                "username": u.username,
                "role": u.role.value,
                "full_name": u.full_name,
                "pin_codes": ", ".join(u.pin_codes or []) or "-",
            }
            for u in users
        ],
    }


def _populate_demo_database(target_engine: Engine, database_url: str, *, pg_schema: str | None) -> dict[str, Any]:
    from app.core.database import ensure_default_config
    from app.models.users import User
    from app.services.allocation import run_routing_and_allocation
    from app.services.intake import process_case_intake_csv
    from seed.demo_activity import seed_demo_activity
    from seed.demo_notes import seed_demo_notes
    from seed.demo_outcomes import seed_demo_outcomes
    from seed.seed_users import DEMO_SEED_PASSWORD as DEFAULT_DEMO_PW
    from seed.seed_users import seed_users

    if not DEMO_CSV_PATH.exists():
        raise FileNotFoundError(f"Demo CSV not found: {DEMO_CSV_PATH}")

    _create_schema_with_alembic(target_engine, database_url, pg_schema=pg_schema)

    password = (os.getenv("DEMO_SEED_PASSWORD") or "").strip() or DEFAULT_DEMO_PW
    SessionFactory = sessionmaker(bind=target_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with SessionFactory() as session:
        ensure_default_config(session)
        user_summary = seed_users(session, password=password)

        actor = (
            session.query(User).filter(User.username == "l1manager").first()
            or session.query(User).filter(User.username == "exec").first()
        )
        if actor is None:
            raise RuntimeError("No manager user found after seed_users().")

        intake = process_case_intake_csv(
            session,
            content=DEMO_CSV_PATH.read_bytes(),
            actor=actor,
            reference_date=date.today(),
        )
        alloc = run_routing_and_allocation(session, actor=actor)
        activity = seed_demo_activity(session)
        notes = seed_demo_notes(session)
        outcomes = seed_demo_outcomes(session)
        summary = _verify_and_summarize(session)

    summary["steps"] = {
        "users": len(user_summary),
        "intake_created": int(intake["created"]),
        "intake_skipped": len(intake["skipped"]),
        "routed_field": int(alloc.get("routed_field", 0)),
        "routed_digital": int(alloc.get("routed_digital", 0)),
        "allocated": (
            len(alloc["allocated"])
            if isinstance(alloc.get("allocated"), list)
            else int(alloc.get("allocated", 0))
        ),
        "unassigned": (
            len(alloc["unassigned"])
            if isinstance(alloc.get("unassigned"), list)
            else int(alloc.get("unassigned", 0))
        ),
        "activity": activity,
        "notes": notes,
        "outcomes": outcomes,
    }
    return summary


def resolve_target_url(target: str | None, database_url: str | None) -> tuple[str, Path | None]:
    """Require an explicit SQLite path or SQLAlchemy URL; never default to backend/recoveriq.db."""
    if bool(target) == bool(database_url):
        raise ValueError("Provide exactly one of --target <sqlite-path> or --database-url <url>.")
    if target:
        raw_path = Path(target).expanduser().resolve()
        return f"sqlite:///{raw_path.as_posix()}", raw_path

    from app.core.database import normalize_database_url

    normalized = normalize_database_url(str(database_url).strip())
    parsed = make_url(normalized)
    if parsed.get_backend_name() == "sqlite":
        db_str = parsed.database or ""
        if not db_str or db_str == ":memory:":
            raise ValueError("In-memory SQLite is not supported for demo_reset; pass a file path.")
        resolved = Path(db_str).expanduser().resolve()
        return f"sqlite:///{resolved.as_posix()}", resolved
    return normalized, None


def create_target_engine(database_url: str, *, pg_schema: str | None = None) -> Engine:
    """Create a SQLAlchemy engine bound to the explicit target URL (and optional PG schema)."""
    from sqlalchemy import create_engine, event

    parsed = make_url(database_url)
    if parsed.get_backend_name() == "sqlite":
        eng = create_engine(
            database_url,
            connect_args={"check_same_thread": False, "timeout": 15},
            future=True,
        )

        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _record) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        return eng

    connect_args: dict[str, Any] = {}
    if pg_schema:
        connect_args["options"] = f"-csearch_path={pg_schema}"
    return create_engine(
        database_url,
        connect_args=connect_args,
        future=True,
        pool_pre_ping=True,
    )


def reset_demo_database(
    *,
    target: str | None = None,
    database_url: str | None = None,
    schema: str | None = None,
    force: bool = False,
    backup_dir: Path | None = None,
) -> dict[str, Any]:
    """Build a fresh demo database safely and return a summary dict (containing zero secrets)."""
    refuse_if_production()
    ephemeral = ensure_runtime_env()

    resolved_url, sqlite_path = resolve_target_url(target, database_url)
    backup_created: Path | None = None

    if sqlite_path is not None:
        if sqlite_path.exists() and sqlite_path.is_dir():
            raise ValueError(f"Target path is a directory, not a database file: {sqlite_path}")
        if _sqlite_has_data(sqlite_path):
            if not force:
                raise FileExistsError(
                    f"Target database already contains data: {sqlite_path}. "
                    "Pass --force to back it up and replace it, or pick a new filename."
                )
            backup_created = _backup_sqlite(sqlite_path, backup_dir)

        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix=f".{sqlite_path.stem}-tmp-",
            suffix=".db",
            dir=str(sqlite_path.parent),
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)

        tmp_url = f"sqlite:///{tmp_path.as_posix()}"
        # Ensure Alembic env.py does not fall back to os.environ["DATABASE_URL"]!
        prev_db_env = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = tmp_url
        eng = create_target_engine(tmp_url)
        try:
            summary = _populate_demo_database(eng, tmp_url, pg_schema=None)
        except Exception:
            eng.dispose()
            tmp_path.unlink(missing_ok=True)
            raise
        else:
            eng.dispose()
            os.replace(tmp_path, sqlite_path)
        finally:
            if prev_db_env is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = prev_db_env

        summary["target"] = str(sqlite_path)
        summary["backend"] = "sqlite"
    else:
        pg_schema = validate_pg_schema(schema or "")
        prev_db_env = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = resolved_url
        admin_eng = create_target_engine(resolved_url, pg_schema=None)
        try:
            inspector = inspect(admin_eng)
            schema_exists = pg_schema in inspector.get_schema_names()
            existing_tables = inspector.get_table_names(schema=pg_schema) if schema_exists else []
            if existing_tables:
                if not force:
                    raise FileExistsError(
                        f"PostgreSQL schema '{pg_schema}' already has {len(existing_tables)} table(s). "
                        "Pass --force to back it up via pg_dump and recreate it, or pick a new schema name."
                    )
                backup_created = _backup_pg_schema(resolved_url, pg_schema, backup_dir)
                with admin_eng.begin() as conn:
                    conn.execute(text(f'DROP SCHEMA "{pg_schema}" CASCADE'))
                    conn.execute(text(f'CREATE SCHEMA "{pg_schema}"'))
            elif not schema_exists:
                with admin_eng.begin() as conn:
                    conn.execute(text(f'CREATE SCHEMA "{pg_schema}"'))
        finally:
            admin_eng.dispose()

        schema_eng = create_target_engine(resolved_url, pg_schema=pg_schema)
        try:
            summary = _populate_demo_database(schema_eng, resolved_url, pg_schema=pg_schema)
        finally:
            schema_eng.dispose()
            if prev_db_env is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = prev_db_env

        summary["target"] = f"schema={pg_schema}"
        summary["backend"] = "postgresql"

    summary["backup_path"] = str(backup_created) if backup_created else None
    summary["used_ephemeral_keys"] = ephemeral
    return summary


def _print_summary(summary: dict[str, Any]) -> None:
    steps = summary["steps"]
    print("\nRecoverIQ clean demo database ready (DEMO ONLY / illustrative data)")
    print(f"  Backend          : {summary['backend']}")
    print(f"  Target           : {summary['target']}")
    if summary.get("backup_path"):
        print(f"  Previous backup  : {summary['backup_path']}")
    if summary.get("used_ephemeral_keys"):
        print("  Note             : Ephemeral dev SECRET_KEY/GATEWAY_WEBHOOK_SECRET used in-process.")
    print(
        f"  Loaded           : users={steps['users']}, csv_created={steps['intake_created']}, "
        f"skipped={steps['intake_skipped']}, field={steps['routed_field']}, "
        f"digital={steps['routed_digital']}, allocated={steps['allocated']}, "
        f"unassigned={steps['unassigned']}"
    )
    print(
        f"  Totals           : cases={summary['total_cases']}, shifts={summary['shifts']}, "
        f"pings={summary['pings']}, notes={summary['notes_total']} {summary['notes_by_language']}, "
        f"learning_decided={summary['learning_decided_cases']}/{summary['learning_min_cases']}"
    )
    r = summary["ramesh"]
    s = summary["sneha"]
    print(
        f"  Ramesh (CASE-{r['case_id']:04d}) : channel={r['channel']}, status={r['status']}, "
        f"assigned={r['assigned_to']}, score={r['score']}, open_promises={r['open_promises']}"
    )
    print(
        f"  Sneha  (CASE-{s['case_id']:04d}) : channel={s['channel']}, status={s['status']}, "
        f"assigned=none, score={s['score']}, payments={s['payments']}, lang={s['preferred_language']}"
    )
    print("\nDemo login accounts (password is read from DEMO_SEED_PASSWORD; never printed):")
    print(f"  {'USERNAME':<12} {'ROLE':<12} {'NAME':<20} PIN CODES")
    print(f"  {'-' * 12} {'-' * 12} {'-' * 20} {'-' * 36}")
    for row in summary["logins"]:
        print(f"  {row['username']:<12} {row['role']:<12} {row['full_name']:<20} {row['pin_codes']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a clean RecoverIQ demo database in a NEW SQLite file or PostgreSQL schema."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--target", help="Explicit path for a new SQLite demo DB file (e.g. demo/demo_run.db).")
    group.add_argument("--database-url", help="Explicit SQLAlchemy database URL (PostgreSQL requires --schema).")
    parser.add_argument("--schema", help="New PostgreSQL schema name (refuses public/system schemas).")
    parser.add_argument("--force", action="store_true", help="Back up existing target data first, then rebuild.")
    parser.add_argument("--backup-dir", type=Path, default=None, help="Directory for backups when --force is used.")
    args = parser.parse_args(argv)

    try:
        summary = reset_demo_database(
            target=args.target,
            database_url=args.database_url,
            schema=args.schema,
            force=args.force,
            backup_dir=args.backup_dir,
        )
    except FileExistsError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR: Demo reset failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1

    _print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
