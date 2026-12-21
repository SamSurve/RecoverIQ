"""Distributed job locks and cross-instance audit hash-chain locking."""

from __future__ import annotations

import logging
import threading
import uuid
import zlib
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.core.redis_client import get_redis_client

logger = logging.getLogger("recoveriq.locks")

_LOCAL_JOB_LOCKS_GUARD = threading.Lock()
_LOCAL_JOB_LOCKS: dict[str, threading.Lock] = {}

_SQLITE_AUDIT_LOCKS_GUARD = threading.Lock()
_SQLITE_AUDIT_LOCKS: dict[str, threading.RLock] = {}

_RELEASE_LUA = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
else
    return 0
end
"""


def _advisory_key(name: str) -> int:
    # Deterministic signed 32-bit key compatible with PostgreSQL pg_try_advisory_lock(bigint).
    return zlib.crc32(name.encode("utf-8")) & 0x7FFFFFFF


def _get_local_job_lock(name: str) -> threading.Lock:
    with _LOCAL_JOB_LOCKS_GUARD:
        lock = _LOCAL_JOB_LOCKS.get(name)
        if lock is None:
            lock = threading.Lock()
            _LOCAL_JOB_LOCKS[name] = lock
        return lock


@contextmanager
def acquire_job_lock(
    name: str,
    *,
    ttl_seconds: int = 300,
    db: Session | None = None,
) -> Iterator[bool]:
    """Acquire a non-blocking lock so only one worker/instance runs a periodic job at a time.

    Priority:
    1. Redis NX EX lock (with owner-token Lua release) when REDIS_URL is configured.
    2. PostgreSQL session advisory lock when db is bound to PostgreSQL.
    3. In-process threading.Lock fallback for SQLite single-instance dev.
    """
    client = get_redis_client()
    if client is not None:
        key = f"recoveriq:lock:{name}"
        token = uuid.uuid4().hex
        acquired = False
        try:
            acquired = bool(client.set(key, token, nx=True, ex=max(5, int(ttl_seconds))))
        except Exception:
            logger.warning("Redis job lock error for %s; falling back to DB/local lock.", name)
            client = None
        else:
            try:
                yield acquired
            finally:
                if acquired:
                    try:
                        client.eval(_RELEASE_LUA, 1, key, token)
                    except Exception:
                        logger.warning("Failed to release Redis job lock %s (will expire via TTL).", name)
            return

    if db is not None:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            adv_key = _advisory_key(f"recoveriq:job:{name}")
            acquired = bool(
                db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": adv_key}).scalar()
            )
            try:
                yield acquired
            finally:
                if acquired:
                    try:
                        db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": adv_key})
                        db.commit()
                    except Exception:
                        logger.warning("Failed to unlock PostgreSQL advisory lock for %s.", name)
            return

    local_lock = _get_local_job_lock(name)
    acquired = local_lock.acquire(blocking=False)
    try:
        yield acquired
    finally:
        if acquired:
            local_lock.release()


def _get_sqlite_audit_lock(db_key: str) -> threading.RLock:
    with _SQLITE_AUDIT_LOCKS_GUARD:
        lock = _SQLITE_AUDIT_LOCKS.get(db_key)
        if lock is None:
            lock = threading.RLock()
            _SQLITE_AUDIT_LOCKS[db_key] = lock
        return lock


def _release_session_audit_lock(session: Session) -> None:
    held: threading.RLock | None = session.info.pop("_sqlite_audit_lock", None)
    if held is not None:
        try:
            held.release()
        except RuntimeError:
            pass


def _ensure_sqlite_release_listener(session: Session) -> None:
    if session.info.get("_sqlite_audit_listener_attached"):
        return
    session.info["_sqlite_audit_listener_attached"] = True

    @event.listens_for(session, "after_transaction_end")
    def _on_tx_end(sess: Session, _transaction: object) -> None:
        if not sess.in_transaction():
            _release_session_audit_lock(sess)


def acquire_audit_chain_lock(db: Session) -> None:
    """Serialize hash-chain reads+appends until the current transaction commits or rolls back.

    - PostgreSQL: transaction-scoped `pg_advisory_xact_lock` (safe across threads,
      workers, and multiple app instances; automatically released on commit/rollback).
    - SQLite: per-database process `RLock` held until outer transaction ends so concurrent
      threads cannot read the same `prev_hash` and fork the chain.
    """
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else "sqlite"

    if dialect == "postgresql":
        adv_key = _advisory_key("recoveriq:audit_log_chain")
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": adv_key})
        return

    if db.info.get("_sqlite_audit_lock") is not None:
        return

    db_url = str(getattr(bind, "url", "sqlite://default"))
    lock = _get_sqlite_audit_lock(db_url)
    lock.acquire()
    db.info["_sqlite_audit_lock"] = lock
    _ensure_sqlite_release_listener(db)
