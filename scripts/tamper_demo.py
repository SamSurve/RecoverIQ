"""Tamper-detection demo script for RecoverIQ's hash-chained audit_logs.

Makes a temporary copy of the local SQLite database, modifies one audit row
in the copy, runs verify_audit_chain() against the copy, prints the result,
and deletes the temporary copy. Never touches the real database and refuses
to run when ENVIRONMENT is production.
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from sqlalchemy.orm import sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import DEFAULT_DB_PATH, get_settings  # noqa: E402
from app.core.database import create_engine_for_url  # noqa: E402
from app.services.audit import verify_audit_chain  # noqa: E402


def run_tamper_demo(source_db: Path | None = None) -> int:
    settings = get_settings()
    if settings.is_production:
        print("ERROR: tamper_demo.py refuses to run when ENVIRONMENT=production.", file=sys.stderr)
        return 1

    db_path = (source_db or DEFAULT_DB_PATH).resolve()
    if not db_path.exists():
        print(f"ERROR: Source database not found: {db_path}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="recoveriq-tamper-demo-") as tmp_dir:
        copy_path = Path(tmp_dir) / "audit_tamper_copy.db"
        shutil.copy2(db_path, copy_path)

        engine = create_engine_for_url(f"sqlite:///{copy_path.as_posix()}")
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        try:
            with SessionLocal() as session:
                clean_ok, clean_broken = verify_audit_chain(session)
                print(f"1. Temporary copy created at {copy_path.name}")
                print(f"2. Baseline chain check on copy: ok={clean_ok}, broken_row={clean_broken}")

            conn = sqlite3.connect(copy_path)
            try:
                target_row = conn.execute(
                    "SELECT id, action FROM audit_logs ORDER BY id ASC LIMIT 1"
                ).fetchone()
                if target_row is None:
                    print("No audit_logs rows found in database to tamper with.")
                    return 1
                row_id, original_action = target_row
                conn.execute(
                    "UPDATE audit_logs SET action = ? WHERE id = ?",
                    ("TAMPERED_ACTION", row_id),
                )
                conn.commit()
                print(f"3. Modified audit_logs row id={row_id} ({original_action} -> TAMPERED_ACTION) in copy only.")
            finally:
                conn.close()

            with SessionLocal() as session:
                tamper_ok, broken_id = verify_audit_chain(session)
                if not tamper_ok and broken_id is not None:
                    print(f"4. TAMPER DETECTED: hash chain verification failed at row id={broken_id}!")
                    return 0
                print("4. ERROR: Tamper was not detected.", file=sys.stderr)
                return 1
        finally:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(run_tamper_demo())
