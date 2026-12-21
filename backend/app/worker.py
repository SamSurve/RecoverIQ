"""Standalone periodic background worker for RecoverIQ (multi-instance safe).

Run with:
    python -m app.worker          # continuous loop
    python -m app.worker --once   # run one locked cycle and exit (useful for cron/smoke checks)
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading

from app.core.database import SessionLocal, init_db, utc_now
from app.core.locks import acquire_job_lock
from app.services.learning import cleanup_expired_learning_records
from app.services.location import cleanup_old_locations
from app.services.overrides import expire_stale_score_overrides
from app.services.promises import (
    DEFAULT_PROMISE_CHECK_MINUTES,
    check_promises,
    get_promise_check_minutes,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("recoveriq.worker")

PERIODIC_JOB_LOCK_NAME = "periodic_maintenance"


def read_check_interval_seconds() -> int:
    """Read configured promise_check_minutes interval from config_settings."""
    db = SessionLocal()
    try:
        minutes = get_promise_check_minutes(db)
    except Exception:
        logger.exception("Failed to read promise_check_minutes; using default.")
        minutes = DEFAULT_PROMISE_CHECK_MINUTES
    finally:
        db.close()
    return max(1, minutes) * 60


def run_periodic_jobs_once(*, ttl_seconds: int = 300) -> dict[str, object]:
    """Execute promise check, override expiry, and retention cleanups under a distributed lock."""
    db = SessionLocal()
    try:
        with acquire_job_lock(PERIODIC_JOB_LOCK_NAME, ttl_seconds=ttl_seconds, db=db) as acquired:
            if not acquired:
                logger.info("Skipping periodic cycle: another instance holds the job lock.")
                return {"skipped": True}

            now = utc_now()
            summary = check_promises(db, now=now)
            if summary["kept"] or summary["broken"]:
                logger.info(
                    "Periodic promise check: checked=%s kept=%s broken=%s still_open=%s",
                    summary["checked"],
                    summary["kept"],
                    summary["broken"],
                    summary["still_open"],
                )
            expired_overrides = expire_stale_score_overrides(db, now=now)
            if expired_overrides:
                logger.info(
                    "Periodic check audited %s expired score override(s).",
                    expired_overrides,
                )
            pruned_locations = cleanup_old_locations(db, now=now)
            if pruned_locations:
                logger.info("Periodic location retention pruned %s row(s).", pruned_locations)
            learning_pruned = cleanup_expired_learning_records(db, now=now)
            if (
                learning_pruned["deleted_overrides"]
                or learning_pruned["deleted_suggestions"]
                or learning_pruned["deleted_revoked_tokens"]
            ):
                logger.info(
                    "Periodic learning retention pruned overrides=%s suggestions=%s tokens=%s.",
                    learning_pruned["deleted_overrides"],
                    learning_pruned["deleted_suggestions"],
                    learning_pruned["deleted_revoked_tokens"],
                )
            return {
                "skipped": False,
                "promises": summary,
                "expired_overrides": expired_overrides,
                "pruned_locations": pruned_locations,
                "learning_pruned": learning_pruned,
            }
    except Exception:
        db.rollback()
        logger.exception("Periodic maintenance job failed.")
        raise
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for the RecoverIQ background worker."""
    parser = argparse.ArgumentParser(description="RecoverIQ periodic background worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single locked maintenance cycle and exit.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=None,
        help="Override sleep interval between cycles (defaults to promise_check_minutes).",
    )
    args = parser.parse_args(argv)

    init_db()

    if args.once:
        result = run_periodic_jobs_once()
        logger.info("Single worker cycle complete: skipped=%s", result.get("skipped"))
        return 0

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s; shutting down worker gracefully.", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    logger.info("RecoverIQ worker started.")
    while not stop_event.is_set():
        interval = (
            max(10, args.interval_seconds)
            if args.interval_seconds is not None
            else read_check_interval_seconds()
        )
        if stop_event.wait(timeout=interval):
            break
        try:
            run_periodic_jobs_once()
        except Exception:
            # Error already logged; keep worker loop alive for the next cycle.
            continue

    logger.info("RecoverIQ worker stopped cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
