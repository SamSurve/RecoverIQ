"""Database engine, session management, UTC type helper, and startup init."""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import DateTime, Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

DEFAULT_DATABASE_URL = "sqlite:///./recoveriq.db"
load_dotenv(Path(__file__).resolve().parents[3] / ".env", override=False)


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
    connect_args = {"check_same_thread": False} if _is_sqlite(database_url) else {}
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
    """Read DATABASE_URL from the environment or fall back to the local SQLite demo DB."""
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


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


def init_db(target_engine: Engine | None = None) -> None:
    """Create all schema tables and ensure default configuration rows exist."""
    import app.models  # noqa: F401 - register all ORM models on Base.metadata

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)

    with Session(bind=active_engine) as session:
        ensure_default_config(session)
