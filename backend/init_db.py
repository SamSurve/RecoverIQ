"""Standalone database initialization script for RecoverIQ."""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import inspect
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import DATABASE_URL, engine, init_db  # noqa: E402
from app.models import ConfigSetting  # noqa: E402


def main() -> None:
    """Create all schema tables and print a short verification summary."""
    init_db(engine)
    tables = sorted(inspect(engine).get_table_names())
    with Session(bind=engine) as session:
        defaults = {row.key: row.value for row in session.query(ConfigSetting).all()}

    print(f"Initialized database: {DATABASE_URL}")
    print(f"Tables ({len(tables)}): {', '.join(tables)}")
    print(f"Config settings ({len(defaults)}): {defaults}")


if __name__ == "__main__":
    main()
