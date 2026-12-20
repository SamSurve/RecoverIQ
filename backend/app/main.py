"""RecoverIQ FastAPI application entry point."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import SessionLocal, init_db, utc_now
from app.routers import (
    agent_actions,
    allocation,
    audit,
    auth,
    cases,
    config,
    dashboard,
    disputes,
    learning,
    location,
    notes,
    nudges,
    payments,
    promises,
    sync,
)
from app.services.location import cleanup_old_locations
from app.services.promises import (
    DEFAULT_PROMISE_CHECK_MINUTES,
    check_promises,
    get_promise_check_minutes,
)

logger = logging.getLogger("recoveriq.scheduler")


def _read_check_interval_seconds() -> int:
    db = SessionLocal()
    try:
        minutes = get_promise_check_minutes(db)
    except Exception:
        logger.exception("Failed to read promise_check_minutes; using default.")
        minutes = DEFAULT_PROMISE_CHECK_MINUTES
    finally:
        db.close()
    return max(1, minutes) * 60


def _run_periodic_promise_check() -> None:
    db = SessionLocal()
    try:
        summary = check_promises(db, now=utc_now())
        if summary["kept"] or summary["broken"]:
            logger.info(
                "Periodic promise check: checked=%s kept=%s broken=%s still_open=%s",
                summary["checked"],
                summary["kept"],
                summary["broken"],
                summary["still_open"],
            )
        pruned = cleanup_old_locations(db, now=utc_now())
        if pruned:
            logger.info("Periodic location retention pruned %s row(s).", pruned)
    except Exception:
        db.rollback()
        logger.exception("Periodic promise check failed.")
    finally:
        db.close()


async def _promise_check_loop() -> None:
    while True:
        interval_seconds = await asyncio.to_thread(_read_check_interval_seconds)
        await asyncio.sleep(interval_seconds)
        await asyncio.to_thread(_run_periodic_promise_check)


def _should_run_promise_scheduler() -> bool:
    try:
        return get_settings().environment.strip().lower() != "test"
    except Exception:
        return False


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Ensure database tables/defaults exist and run periodic promise checks outside test mode."""
    init_db()
    scheduler_task: asyncio.Task[None] | None = None
    if _should_run_promise_scheduler():
        scheduler_task = asyncio.create_task(_promise_check_loop())
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            with suppress(asyncio.CancelledError):
                await scheduler_task


def _configured_cors_origins() -> list[str]:
    try:
        return get_settings().cors_origins_list
    except Exception:
        # Allow schema-only test imports when SECRET_KEY is intentionally unset.
        return ["http://localhost:5173", "http://127.0.0.1:5173"]


app = FastAPI(title="RecoverIQ", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)
app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(allocation.router)
app.include_router(config.router)
app.include_router(dashboard.router)
app.include_router(location.router)
app.include_router(agent_actions.router)
app.include_router(nudges.router)
app.include_router(payments.router)
app.include_router(promises.router)
app.include_router(disputes.router)
app.include_router(audit.router)
app.include_router(notes.router)
app.include_router(sync.router)
app.include_router(learning.router)
