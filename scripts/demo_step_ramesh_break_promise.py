"""Demo checkpoint script: create Ramesh's promise and break/escalate it via demo time override.

Requires an explicit --target (SQLite file) or --database-url (with --schema for PostgreSQL).
Refuses ENVIRONMENT=production. Never prints passwords, keys, or secrets.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy.orm import sessionmaker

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


def run_ramesh_break_promise(
    *,
    target: str | None = None,
    database_url: str | None = None,
    schema: str | None = None,
    promise_days: int = 3,
) -> dict[str, Any]:
    """Create Ramesh's promise (if none open) and evaluate past grace so it breaks & escalates."""
    refuse_if_production()
    ensure_runtime_env()

    resolved_url, sqlite_path = resolve_target_url(target, database_url)
    if sqlite_path is not None and not sqlite_path.exists():
        raise FileNotFoundError(f"Target database does not exist: {sqlite_path}")
    pg_schema = validate_pg_schema(schema or "") if sqlite_path is None else None

    from app.core.database import utc_now
    from app.models.cases import Case
    from app.models.enums import PromiseStatus
    from app.models.users import LoanAccount, User
    from app.services.payments import get_case_payment_totals
    from app.services.promises import (
        check_promises,
        create_promise,
        get_promise_grace_hours,
        get_promise_timezone,
    )

    eng = create_target_engine(resolved_url, pg_schema=pg_schema)
    SessionFactory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        with SessionFactory() as session:
            ramesh = (
                session.query(Case)
                .join(LoanAccount, Case.account_id == LoanAccount.id)
                .filter(LoanAccount.account_number == "DEMO-ACC-0001")
                .first()
            )
            if ramesh is None:
                raise RuntimeError("Ramesh (DEMO-ACC-0001) not found in target database.")
            agent1 = session.query(User).filter(User.username == "agent1").first()
            l2 = session.query(User).filter(User.username == "l2manager").first()
            if agent1 is None or l2 is None:
                raise RuntimeError("Demo users agent1/l2manager not found in target database.")

            tz = get_promise_timezone(session)
            grace_hours = get_promise_grace_hours(session)
            score_before = int(ramesh.risk_score or 0)
            totals = get_case_payment_totals(session, ramesh)
            amount_due = Decimal(str(totals["amount_due"]))

            from app.models.engagement import Promise

            open_promise = (
                session.query(Promise)
                .filter(Promise.case_id == ramesh.id, Promise.status == PromiseStatus.OPEN)
                .first()
            )
            already_broken = (
                session.query(Promise)
                .filter(Promise.case_id == ramesh.id, Promise.status == PromiseStatus.BROKEN)
                .order_by(Promise.id.desc())
                .first()
            )
            if open_promise is None and already_broken is not None and ramesh.next_action == "ESCALATED_TO_MANAGER":
                return {
                    "case_id": ramesh.id,
                    "promise_created": False,
                    "promised_date": already_broken.promised_date.isoformat(),
                    "evaluated_at_local": utc_now().astimezone(tz).isoformat(),
                    "broken_count": 0,
                    "score_before": score_before,
                    "score_after": score_before,
                    "broken_promises_total": int(ramesh.account.broken_promises or 0),
                    "case_status": ramesh.status.value,
                    "next_action": ramesh.next_action,
                    "already_escalated": True,
                }

            created_now = False
            if open_promise is None:
                if amount_due <= Decimal("0.00"):
                    raise RuntimeError("Ramesh has zero amount due; cannot create a demo promise.")
                promised_date = utc_now().astimezone(tz).date() + timedelta(days=promise_days)
                created = create_promise(
                    session,
                    case_id=ramesh.id,
                    agent=agent1,
                    promised_date=promised_date,
                    promised_amount=amount_due,
                    note="Demo checkpoint promise (expected to break).",
                )
                target_date = created["promised_date"]
                created_now = True
            else:
                target_date = open_promise.promised_date

            # Move clock to end of promised_date + grace_hours + 1 hour buffer.
            after_grace_local = datetime.combine(
                target_date + timedelta(days=1),
                time(0, 0),
                tzinfo=tz,
            ) + timedelta(hours=grace_hours + 1)

            result = check_promises(
                session,
                now=after_grace_local,
                scope_user_ids={agent1.id, l2.id},
                actor=l2,
            )
            session.expire_all()
            refreshed = session.get(Case, ramesh.id)
            assert refreshed is not None
            return {
                "case_id": refreshed.id,
                "promise_created": created_now,
                "promised_date": target_date.isoformat(),
                "evaluated_at_local": after_grace_local.isoformat(),
                "broken_count": int(result["broken"]),
                "score_before": score_before,
                "score_after": int(refreshed.risk_score or 0),
                "broken_promises_total": int(refreshed.account.broken_promises or 0),
                "case_status": refreshed.status.value,
                "next_action": refreshed.next_action,
            }
    finally:
        eng.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Demo checkpoint: create Ramesh's promise and trigger broken-promise escalation."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--target", help="Path to demo SQLite database.")
    group.add_argument("--database-url", help="Explicit SQLAlchemy database URL.")
    parser.add_argument("--schema", help="PostgreSQL schema name.")
    parser.add_argument("--promise-days", type=int, default=3, help="Days ahead for created promise (default 3).")
    args = parser.parse_args(argv)

    try:
        summary = run_ramesh_break_promise(
            target=args.target,
            database_url=args.database_url,
            schema=args.schema,
            promise_days=args.promise_days,
        )
    except Exception as exc:
        print(f"ERROR: Checkpoint failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1

    print("Checkpoint complete: Ramesh broken-promise escalation")
    print(f"  Case             : CASE-{summary['case_id']:04d}")
    print(f"  Promise created  : {summary['promise_created']} (due {summary['promised_date']})")
    print(f"  Demo clock (IST) : {summary['evaluated_at_local']}")
    print(f"  Promises broken  : {summary['broken_count']} (account total={summary['broken_promises_total']})")
    print(f"  Score            : {summary['score_before']} -> {summary['score_after']}")
    print(f"  Case status      : {summary['case_status']} (NOT Paid/Closed)")
    print(f"  Next action      : {summary['next_action']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
