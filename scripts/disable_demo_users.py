"""Disable all built-in RecoverIQ demo staff accounts safely (idempotent, audited).

Usage:
    python scripts/disable_demo_users.py --dry-run
    python scripts/disable_demo_users.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for candidate in (PROJECT_ROOT, BACKEND_DIR):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.core.database import engine  # noqa: E402
from app.models.users import User  # noqa: E402
from app.services.audit import log_action  # noqa: E402

DEMO_USERNAMES: tuple[str, ...] = (
    "exec",
    "l1manager",
    "l2manager",
    "agent1",
    "agent2",
    "agent3",
)


def disable_demo_users(session: Session, *, dry_run: bool = False) -> dict[str, str]:
    """Set is_active=False on every known demo account and audit each change."""
    summary: dict[str, str] = {}
    users = {
        u.username: u
        for u in session.query(User).filter(User.username.in_(DEMO_USERNAMES)).all()
    }
    changed = False
    for username in DEMO_USERNAMES:
        user = users.get(username)
        if user is None:
            summary[username] = "missing"
            continue
        if not user.is_active:
            summary[username] = "already_disabled"
            continue
        if dry_run:
            summary[username] = "would_disable"
            continue
        user.is_active = False
        changed = True
        log_action(
            session,
            action="DEMO_USER_DISABLED",
            entity_type="USER",
            entity_id=str(user.id),
            actor_id=None,
            actor_role="CLI_ADMIN",
            details={"username": user.username, "role": user.role.value},
        )
        summary[username] = "disabled"

    if changed and not dry_run:
        session.commit()
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Disable RecoverIQ demo staff accounts.")
    parser.add_argument("--dry-run", action="store_true", help="Report changes without saving.")
    args = parser.parse_args(argv)

    with Session(bind=engine) as session:
        summary = disable_demo_users(session, dry_run=args.dry_run)

    prefix = "[DRY RUN] " if args.dry_run else ""
    print(f"{prefix}Demo user disable summary:")
    for username, status in summary.items():
        print(f"  - {username}: {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
