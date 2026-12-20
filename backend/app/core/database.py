"""Database engine, session management, UTC type helper, and startup init."""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import datetime, timezone

from dotenv import load_dotenv
from sqlalchemy import DateTime, Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import DEFAULT_DATABASE_URL, ENV_FILE

load_dotenv(ENV_FILE, override=False)


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator[datetime]):
    """Store timestamps in UTC and return timezone-aware UTC datetimes on SQLite/PostgreSQL."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    """Shared SQLAlchemy declarative base for all RecoverIQ ORM models."""


def _is_sqlite(database_url: str) -> bool:
    return make_url(database_url).get_backend_name() == "sqlite"


def create_engine_for_url(database_url: str) -> Engine:
    """Create a SQLAlchemy engine configured for SQLite (demo) or PostgreSQL."""
    connect_args = {"check_same_thread": False, "timeout": 15} if _is_sqlite(database_url) else {}
    target_engine = create_engine(
        database_url,
        connect_args=connect_args,
        future=True,
        pool_pre_ping=not _is_sqlite(database_url),
    )

    if _is_sqlite(database_url):
        # SQLite disables foreign key enforcement unless enabled per connection.
        @event.listens_for(target_engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return target_engine


def get_database_url() -> str:
    """Read DATABASE_URL from the environment or fall back to backend/recoveriq.db."""
    return os.getenv("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL


DATABASE_URL = get_database_url()
engine = create_engine_for_url(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and close it after use."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_default_config(session: Session) -> None:
    """Insert required default config_settings rows if they do not already exist."""
    from app.models.governance import DEFAULT_CONFIG_SETTINGS, ConfigSetting

    existing_keys = {row[0] for row in session.query(ConfigSetting.key).all()}
    added = False
    for key, value in DEFAULT_CONFIG_SETTINGS.items():
        if key not in existing_keys:
            session.add(ConfigSetting(key=key, value=value))
            added = True
    if added:
        session.commit()


def _ensure_optional_columns(target_engine: Engine) -> None:
    """Idempotently add columns introduced after Module 1 to existing databases."""
    from sqlalchemy import inspect, text

    upgrades: dict[str, list[tuple[str, str]]] = {
        "borrowers": [
            ("phone_hash", "VARCHAR(64)"),
            ("do_not_contact", "BOOLEAN NOT NULL DEFAULT 0"),
            ("do_not_contact_at", "DATETIME"),
            ("do_not_contact_source", "VARCHAR(32)"),
        ],
        "payments": [
            ("payment_link_id", "INTEGER REFERENCES payment_links(id)"),
        ],
        "loan_accounts": [
            ("broken_promises", "INTEGER NOT NULL DEFAULT 0"),
        ],
        "cases": [
            ("next_action", "VARCHAR(64)"),
            ("next_action_note", "TEXT"),
        ],
        "visits": [
            ("client_action_id", "VARCHAR(64)"),
            ("captured_at", "DATETIME"),
        ],
        "promises": [
            ("note", "TEXT"),
            ("cancel_reason", "TEXT"),
            ("created_at", "DATETIME"),
            ("resolved_at", "DATETIME"),
            ("client_action_id", "VARCHAR(64)"),
            ("captured_at", "DATETIME"),
        ],
        "disputes": [
            ("reason_code", "VARCHAR(40)"),
            ("created_by", "INTEGER REFERENCES users(id)"),
            ("resolution_outcome", "VARCHAR(40)"),
            ("resolution_note", "TEXT"),
            ("resolved_by", "INTEGER REFERENCES users(id)"),
            ("created_at", "DATETIME"),
            ("resolved_at", "DATETIME"),
        ],
        "contact_attempts": [
            ("language", "VARCHAR(16)"),
            ("client_action_id", "VARCHAR(64)"),
            ("captured_at", "DATETIME"),
        ],
        "borrower_notes": [
            ("reason_code", "VARCHAR(40)"),
            ("stated_promise_date", "DATE"),
            ("sentiment_score", "FLOAT"),
            ("sentiment_matches", "JSON"),
            ("sentiment_original", "VARCHAR(16)"),
            ("sentiment_original_score", "FLOAT"),
            ("sentiment_override_reason", "TEXT"),
            ("sentiment_overridden_by", "INTEGER REFERENCES users(id)"),
            ("sentiment_overridden_at", "DATETIME"),
            ("client_action_id", "VARCHAR(64)"),
            ("captured_at", "DATETIME"),
        ],
    }

    is_pg = target_engine.dialect.name == "postgresql"
    inspector = inspect(target_engine)
    table_names = set(inspector.get_table_names())
    for table_name, additions in upgrades.items():
        if table_name not in table_names:
            continue
        existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
        for col_name, col_ddl in additions:
            if col_name not in existing_cols:
                ddl = col_ddl.replace("DATETIME", "TIMESTAMP WITH TIME ZONE") if is_pg else col_ddl
                with target_engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {ddl}"))

    if "borrowers" in table_names:
        with target_engine.begin() as conn:
            conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_borrowers_phone_hash ON borrowers(phone_hash)")
            )

    # SQLite ALTER TABLE cannot declare UNIQUE inline, so enforce uniqueness via unique indexes.
    for table_name in ("visits", "contact_attempts", "borrower_notes", "promises"):
        if table_name not in table_names:
            continue
        indexes = inspector.get_indexes(table_name)
        has_unique = any(
            bool(idx.get("unique")) and idx.get("column_names") == ["client_action_id"]
            for idx in indexes
        )
        unique_constraints = inspector.get_unique_constraints(table_name)
        has_constraint = any(
            uc.get("column_names") == ["client_action_id"]
            for uc in unique_constraints
        )
        if not has_unique and not has_constraint:
            with target_engine.begin() as conn:
                conn.execute(
                    text(
                        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{table_name}_client_action_id "
                        f"ON {table_name}(client_action_id)"
                    )
                )


def init_db(target_engine: Engine | None = None) -> None:
    """Create all schema tables and ensure default configuration rows exist."""
    import app.models  # noqa: F401 - register all ORM models on Base.metadata

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)
    _ensure_optional_columns(active_engine)

    with Session(bind=active_engine) as session:
        ensure_default_config(session)
