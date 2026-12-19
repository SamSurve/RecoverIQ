"""Idempotent DEMO-ONLY seed script creating RecoverIQ's 6 demo staff users."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import engine, init_db  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.users import User  # noqa: E402

# DEMO ONLY: Override via DEMO_SEED_PASSWORD environment variable. Never use in production.
DEMO_SEED_PASSWORD = os.getenv("DEMO_SEED_PASSWORD", "Demo@123")

DEMO_USERS = [
    {
        "username": "exec",
        "full_name": "Executive Demo",
        "role": UserRole.EXECUTIVE,
        "manager_username": None,
        "pin_codes": [],
    },
    {
        "username": "l1manager",
        "full_name": "L1 Manager Demo",
        "role": UserRole.L1_MANAGER,
        "manager_username": "exec",
        "pin_codes": ["411030", "411001", "422001", "400001", "400050", "400068", "440001", "440010"],
    },
    {
        "username": "l2manager",
        "full_name": "L2 Manager Demo",
        "role": UserRole.L2_MANAGER,
        "manager_username": "l1manager",
        "pin_codes": ["411030", "411001", "422001", "400001", "400050", "400068", "440001", "440010"],
    },
    {
        "username": "agent1",
        "full_name": "Agent One Demo",
        "role": UserRole.AGENT,
        "manager_username": "l2manager",
        "pin_codes": ["411030", "411001"],
    },
    {
        "username": "agent2",
        "full_name": "Agent Two Demo",
        "role": UserRole.AGENT,
        "manager_username": "l2manager",
        "pin_codes": ["422001"],
    },
    {
        "username": "agent3",
        "full_name": "Agent Three Demo",
        "role": UserRole.AGENT,
        "manager_username": "l2manager",
        "pin_codes": ["400001", "400050", "400068", "440001", "440010"],
    },
]


def seed_users(session: Session, password: str | None = None) -> dict[str, str]:
    """Create or verify the 6 DEMO-ONLY staff users without duplicating records."""
    effective_password = password if password is not None else DEMO_SEED_PASSWORD
    results: dict[str, str] = {}
    users_by_name: dict[str, User] = {
        user.username: user for user in session.query(User).all()
    }

    for spec in DEMO_USERS:
        username = spec["username"]
        existing = users_by_name.get(username)
        manager_username = spec["manager_username"]
        manager_id = users_by_name[manager_username].id if manager_username else None

        if existing is None:
            user = User(
                username=username,
                password_hash=hash_password(effective_password),
                full_name=spec["full_name"],
                role=spec["role"],
                manager_id=manager_id,
                pin_codes=list(spec["pin_codes"]),
                is_active=True,
            )
            session.add(user)
            session.flush()
            users_by_name[username] = user
            results[username] = "created"
        else:
            existing.manager_id = manager_id
            existing.pin_codes = list(spec["pin_codes"])
            results[username] = "existing"

    session.commit()
    return results


def main() -> None:
    """Initialize database schema and idempotently seed DEMO-ONLY staff users."""
    init_db(engine)
    with Session(bind=engine) as session:
        summary = seed_users(session)
    print(f"DEMO ONLY user seed complete: {summary}")


if __name__ == "__main__":
    main()
