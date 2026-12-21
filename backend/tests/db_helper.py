"""Shared test database helper supporting isolated SQLite files and PostgreSQL schemas."""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

from sqlalchemy import Engine, event, text

from app.core.database import create_engine_for_url, normalize_database_url

_SAFE_SCHEMA_RE = re.compile(r"^[a-z0-9_]+$")


def get_test_postgres_url() -> str | None:
    """Return normalized TEST_DATABASE_URL when running tests against PostgreSQL."""
    raw = os.getenv("TEST_DATABASE_URL", "").strip()
    if not raw:
        return None
    normalized = normalize_database_url(raw)
    if normalized.startswith("postgresql"):
        return normalized
    return None


def is_postgres_test_env() -> bool:
    """Return True when the suite is configured to run against PostgreSQL."""
    return get_test_postgres_url() is not None


def _drop_schema(base_url: str, schema_name: str) -> None:
    if not _SAFE_SCHEMA_RE.match(schema_name):
        raise ValueError(f"Unsafe schema name: {schema_name}")
    admin_engine = create_engine_for_url(base_url, pool_size=1, max_overflow=0)
    try:
        with admin_engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
    finally:
        admin_engine.dispose()


_CREATED_PG_SCHEMAS: list[tuple[str, str]] = []


def create_test_engine(db_path: Path | None = None, *, sqlite_name: str = "test.db") -> Engine:
    """Create an isolated SQLite engine (default) or isolated PostgreSQL schema engine.

    When TEST_DATABASE_URL points at PostgreSQL, each call allocates a fresh schema
    (`test_<hex>`) and sets `search_path` on every connection, ensuring full isolation
    even across parallel connections and threads.
    """
    pg_url = get_test_postgres_url()
    if pg_url is None:
        if db_path is None:
            raise ValueError("db_path is required for SQLite test engines.")
        target = db_path if db_path.suffix else db_path / sqlite_name
        return create_engine_for_url(f"sqlite:///{target.as_posix()}")

    schema_name = f"test_{uuid.uuid4().hex[:16]}"
    admin_engine = create_engine_for_url(pg_url, pool_size=1, max_overflow=0)
    try:
        with admin_engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
    finally:
        admin_engine.dispose()

    _CREATED_PG_SCHEMAS.append((pg_url, schema_name))

    test_engine = create_engine_for_url(pg_url, pool_size=5, max_overflow=10)

    @event.listens_for(test_engine, "connect")
    def _set_search_path(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute(f'SET search_path TO "{schema_name}"')
        cursor.close()
        # Commit SET search_path so a subsequent ROLLBACK (e.g. IntegrityError) never
        # reverts the PostgreSQL session back to the public schema.
        dbapi_connection.commit()

    return test_engine


def cleanup_postgres_schemas() -> None:
    """Drop all temporary PostgreSQL schemas created during the pytest session."""
    while _CREATED_PG_SCHEMAS:
        base_url, schema_name = _CREATED_PG_SCHEMAS.pop()
        try:
            _drop_schema(base_url, schema_name)
        except Exception:
            pass
