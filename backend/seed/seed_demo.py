"""Idempotent non-production demo bootstrapper (users + 50-case CSV + routing/allocation)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import engine, init_db  # noqa: E402
from app.models.cases import Case  # noqa: E402
from app.models.users import User  # noqa: E402
from app.services.allocation import run_routing_and_allocation  # noqa: E402
from app.services.intake import process_case_intake_csv  # noqa: E402
from seed.seed_users import seed_users  # noqa: E402

DEMO_CSV_PATH = BACKEND_DIR / "seed" / "demo_cases_50.csv"


def main() -> int:
    """Refuse production; idempotently seed demo users and the 50-case illustrative CSV."""
    env_name = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower()
    if env_name in ("production", "prod"):
        print("ERROR: SEED_DEMO_DATA refused because ENVIRONMENT=production.", file=sys.stderr)
        return 1

    demo_password = os.getenv("DEMO_SEED_PASSWORD", "").strip()
    if not demo_password or "replace-with-" in demo_password.lower():
        print(
            "ERROR: Set a real non-placeholder DEMO_SEED_PASSWORD when SEED_DEMO_DATA=true.",
            file=sys.stderr,
        )
        return 1

    init_db(engine)
    with Session(bind=engine) as session:
        user_summary = seed_users(session, password=demo_password)
        print(f"Demo users seeded: {user_summary}")

        existing_cases = session.query(Case).count()
        if existing_cases > 0:
            print(f"Skipping demo CSV intake: database already has {existing_cases} case(s).")
            return 0

        if not DEMO_CSV_PATH.exists():
            print(f"ERROR: Demo CSV not found at {DEMO_CSV_PATH}.", file=sys.stderr)
            return 1

        actor = session.query(User).filter(User.username == "l1manager").first()
        if actor is None:
            actor = session.query(User).filter(User.username == "exec").first()
        if actor is None:
            print("ERROR: No manager account found to run demo intake.", file=sys.stderr)
            return 1

        intake = process_case_intake_csv(
            session,
            content=DEMO_CSV_PATH.read_bytes(),
            actor=actor,
        )
        alloc = run_routing_and_allocation(session, actor=actor)
        print(
            "Demo CSV seeded: "
            f"created={intake['created']} updated={intake['updated']} "
            f"skipped={len(intake['skipped'])} allocated={alloc.get('allocated', 0)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
