"""Database restore helper supporting SQLite and PostgreSQL (psql).

Requires explicit --confirm to overwrite an existing database. Never prints secrets.
Usage:
    python scripts/restore_db.py --input backups/recoveriq-backup.sql --confirm
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for candidate in (PROJECT_ROOT, BACKEND_DIR):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.core.database import get_database_url  # noqa: E402


def restore_sqlite(input_path: Path, db_path: Path) -> None:
    if not input_path.exists():
        raise FileNotFoundError(f"Backup file not found: {input_path}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(input_path))
    dst = sqlite3.connect(str(db_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def restore_postgres(input_path: Path, database_url: str) -> None:
    if not input_path.exists():
        raise FileNotFoundError(f"Backup file not found: {input_path}")
    parsed = make_url(database_url)
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    cmd = [
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-h",
        parsed.host or "localhost",
        "-p",
        str(parsed.port or 5432),
        "-U",
        parsed.username or "postgres",
        "-d",
        parsed.database or "postgres",
        "-f",
        str(input_path),
    ]
    subprocess.run(cmd, env=env, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Restore RecoverIQ database from backup.")
    parser.add_argument("--input", required=True, help="Backup file path.")
    parser.add_argument("--database-url", default=None, help="Overrides DATABASE_URL env var.")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Required confirmation flag before overwriting target database.",
    )
    args = parser.parse_args(argv)

    if not args.confirm:
        print("ERROR: Refusing to restore without --confirm flag.", file=sys.stderr)
        return 1

    url_str = (args.database_url or get_database_url()).strip()
    parsed = make_url(url_str)
    input_path = Path(args.input)

    try:
        if parsed.get_backend_name() == "sqlite":
            restore_sqlite(input_path, Path(parsed.database or ""))
        else:
            restore_postgres(input_path, url_str)
    except Exception as exc:
        print(f"ERROR: Restore failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1

    print(f"Restore complete from: {input_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
