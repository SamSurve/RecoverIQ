"""Database backup helper supporting SQLite (online backup) and PostgreSQL (pg_dump).

Never prints database passwords or secrets.
Usage:
    python scripts/backup_db.py --output backups/recoveriq-backup.sql
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for candidate in (PROJECT_ROOT, BACKEND_DIR):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.core.database import get_database_url  # noqa: E402


def _default_output_path(is_sqlite: bool) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ext = "db" if is_sqlite else "sql"
    return Path("backups") / f"recoveriq-{stamp}.{ext}"


def backup_sqlite(db_path: Path, output_path: Path) -> None:
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(output_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def backup_postgres(database_url: str, output_path: Path) -> None:
    parsed = make_url(database_url)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    cmd = [
        "pg_dump",
        "--no-owner",
        "--no-privileges",
        "-h",
        parsed.host or "localhost",
        "-p",
        str(parsed.port or 5432),
        "-U",
        parsed.username or "postgres",
        "-d",
        parsed.database or "postgres",
        "-f",
        str(output_path),
    ]
    subprocess.run(cmd, env=env, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Back up RecoverIQ SQLite or PostgreSQL database.")
    parser.add_argument("--database-url", default=None, help="Overrides DATABASE_URL env var.")
    parser.add_argument("--output", default=None, help="Backup file destination path.")
    args = parser.parse_args(argv)

    url_str = (args.database_url or get_database_url()).strip()
    parsed = make_url(url_str)
    is_sqlite = parsed.get_backend_name() == "sqlite"
    output_path = Path(args.output) if args.output else _default_output_path(is_sqlite)

    try:
        if is_sqlite:
            backup_sqlite(Path(parsed.database or ""), output_path)
        else:
            backup_postgres(url_str, output_path)
    except Exception as exc:
        print(f"ERROR: Backup failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1

    size_bytes = output_path.stat().st_size if output_path.exists() else 0
    print(f"Backup complete: {output_path} ({size_bytes} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
