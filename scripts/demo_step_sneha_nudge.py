"""Demo checkpoint script: show Sneha's 9 PM quiet-hours block and 10 AM mock nudge + pay link.

Requires an explicit --target (SQLite file) or --database-url (with --schema for PostgreSQL).
Refuses ENVIRONMENT=production. Never prints passwords, webhook secrets, or encryption keys.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import joinedload, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
BACKEND_DIR = PROJECT_ROOT / "backend"
for _p in (PROJECT_ROOT, SCRIPTS_DIR, BACKEND_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from demo_reset import (  # noqa: E402
    create_target_engine,
    ensure_runtime_env,
    refuse_if_production,
    resolve_target_url,
    validate_pg_schema,
)


def run_sneha_nudge(
    *,
    target: str | None = None,
    database_url: str | None = None,
    schema: str | None = None,
) -> dict[str, Any]:
    """Run Sneha's 9 PM blocked nudge and 10 AM sent nudge, returning status and payment URL."""
    refuse_if_production()
    ensure_runtime_env()

    resolved_url, sqlite_path = resolve_target_url(target, database_url)
    if sqlite_path is not None and not sqlite_path.exists():
        raise FileNotFoundError(f"Target database does not exist: {sqlite_path}")
    pg_schema = validate_pg_schema(schema or "") if sqlite_path is None else None

    from app.core.config import get_settings
    from app.core.database import utc_now
    from app.models.cases import Case
    from app.models.users import LoanAccount, User
    from app.services.nudges import get_nudge_rules, send_nudge_for_case

    settings = get_settings()
    if settings.is_production:
        raise RuntimeError("Refusing to run demo_step_sneha_nudge in production.")

    eng = create_target_engine(resolved_url, pg_schema=pg_schema)
    SessionFactory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        with SessionFactory() as session:
            sneha = (
                session.query(Case)
                .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
                .join(LoanAccount, Case.account_id == LoanAccount.id)
                .filter(LoanAccount.account_number == "DEMO-ACC-0002")
                .first()
            )
            if sneha is None:
                raise RuntimeError("Sneha (DEMO-ACC-0002) not found in target database.")
            actor = (
                session.query(User).filter(User.username == "l2manager").first()
                or session.query(User).filter(User.username == "l1manager").first()
            )
            if actor is None:
                raise RuntimeError("Demo user l2manager/l1manager not found in target database.")

            rules = get_nudge_rules(session)
            tz = rules["tz"]
            local_today = utc_now().astimezone(tz).date()
            at_9pm = datetime.combine(local_today, time(21, 0), tzinfo=tz)
            at_10am = datetime.combine(local_today, time(10, 0), tzinfo=tz)

            blocked = send_nudge_for_case(
                session,
                case=sneha,
                actor=actor,
                settings=settings,
                at=at_9pm,
                rules=rules,
            )
            sent = send_nudge_for_case(
                session,
                case=sneha,
                actor=actor,
                settings=settings,
                at=at_10am,
                rules=rules,
            )
            pay_link = sent.get("payment_link") or {}
            return {
                "case_id": sneha.id,
                "blocked_time": at_9pm.isoformat(),
                "blocked_status": blocked.get("status"),
                "blocked_reason": blocked.get("reason"),
                "sent_time": at_10am.isoformat(),
                "sent_status": sent.get("status"),
                "sent_channel": sent.get("channel").value if sent.get("channel") else None,
                "sent_language": sent.get("language"),
                "sent_reason": sent.get("reason"),
                "is_mock": bool(sent.get("is_mock", True)),
                "payment_url": pay_link.get("url"),
                "payment_link_expires_at": (
                    pay_link["expires_at"].isoformat() if pay_link.get("expires_at") else None
                ),
            }
    finally:
        eng.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Demo checkpoint: show Sneha's 9 PM quiet-hours block and 10 AM mock send."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--target", help="Path to demo SQLite database.")
    group.add_argument("--database-url", help="Explicit SQLAlchemy database URL.")
    parser.add_argument("--schema", help="PostgreSQL schema name.")
    args = parser.parse_args(argv)

    try:
        summary = run_sneha_nudge(
            target=args.target,
            database_url=args.database_url,
            schema=args.schema,
        )
    except Exception as exc:
        print(f"ERROR: Checkpoint failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1

    print("Checkpoint complete: Sneha quiet-hours block & 10 AM mock nudge")
    print(f"  Case        : CASE-{summary['case_id']:04d}")
    print(f"  9 PM attempt: {summary['blocked_status']} ({summary['blocked_time']})")
    print(f"    Reason    : {summary['blocked_reason']}")
    print(
        f"  10 AM send  : {summary['sent_status']} via {summary['sent_channel']} "
        f"(lang={summary['sent_language']}, mock={summary['is_mock']})"
    )
    if summary.get("payment_url"):
        print(f"  Payment link: {summary['payment_url']}")
    else:
        print(f"  Note        : {summary['sent_reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
