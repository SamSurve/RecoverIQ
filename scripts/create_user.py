"""Create a real RecoverIQ staff user with a strong password (never prints the password).

Usage (from project root or inside the backend container):
    python scripts/create_user.py --username ananya.rao --full-name "Ananya Rao" --role L2_MANAGER --branch Pune-Main --region West
Password is read from RECOVERIQ_NEW_USER_PASSWORD env var or interactively via getpass.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import sys
from pathlib import Path

from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for candidate in (PROJECT_ROOT, BACKEND_DIR):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.core.database import engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.users import User  # noqa: E402
from app.services.audit import log_action  # noqa: E402

_DISALLOWED_PASSWORDS = frozenset({"demo@123", "password", "password123", "changeme", "admin@123"})


def validate_strong_password(password: str) -> str | None:
    """Return an error message if password does not meet minimum bank-onboarding strength."""
    if not password or len(password) < 12:
        return "Password must be at least 12 characters long."
    if password.strip().lower() in _DISALLOWED_PASSWORDS:
        return "Password cannot be a known demo or default password."
    if not re.search(r"[A-Z]", password):
        return "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must include at least one lowercase letter."
    if not re.search(r"\d", password):
        return "Password must include at least one digit."
    if not re.search(r"[^A-Za-z0-9]", password):
        return "Password must include at least one symbol."
    return None


def create_user(
    session: Session,
    *,
    username: str,
    full_name: str,
    role: UserRole,
    password: str,
    manager_username: str | None = None,
    pin_codes: list[str] | None = None,
    branch: str | None = None,
    region: str | None = None,
) -> User:
    """Validate and insert a new active user with an audited USER_CREATED entry."""
    clean_username = username.strip()
    if not clean_username:
        raise ValueError("Username is required.")
    clean_name = full_name.strip()
    if not clean_name:
        raise ValueError("Full name is required.")
    pw_error = validate_strong_password(password)
    if pw_error is not None:
        raise ValueError(pw_error)

    if session.query(User).filter(User.username == clean_username).first() is not None:
        raise ValueError(f"User '{clean_username}' already exists.")

    manager_id: int | None = None
    if manager_username:
        mgr = session.query(User).filter(User.username == manager_username.strip()).first()
        if mgr is None:
            raise ValueError(f"Manager '{manager_username}' not found.")
        manager_id = mgr.id

    user = User(
        username=clean_username,
        password_hash=hash_password(password),
        full_name=clean_name,
        role=role,
        manager_id=manager_id,
        pin_codes=[p.strip() for p in (pin_codes or []) if p.strip()],
        branch=branch.strip() if branch and branch.strip() else None,
        region=region.strip() if region and region.strip() else None,
        is_active=True,
    )
    session.add(user)
    session.flush()
    log_action(
        session,
        action="USER_CREATED",
        entity_type="USER",
        entity_id=str(user.id),
        actor_id=None,
        actor_role="CLI_ADMIN",
        details={
            "username": user.username,
            "role": user.role.value,
            "branch": user.branch,
            "region": user.region,
            "pin_code_count": len(user.pin_codes),
        },
    )
    session.commit()
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a real RecoverIQ user account.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--full-name", required=True)
    parser.add_argument("--role", required=True, choices=[r.value for r in UserRole])
    parser.add_argument("--manager-username", default=None)
    parser.add_argument("--pin-codes", default="", help="Comma-separated 6-digit pin codes.")
    parser.add_argument("--branch", default=None)
    parser.add_argument("--region", default=None)
    args = parser.parse_args(argv)

    password = os.getenv("RECOVERIQ_NEW_USER_PASSWORD", "")
    if not password:
        password = getpass.getpass("New user password (min 12 chars, mixed): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("ERROR: Passwords do not match.", file=sys.stderr)
            return 1

    pin_list = [p.strip() for p in args.pin_codes.split(",") if p.strip()]
    with Session(bind=engine) as session:
        try:
            user = create_user(
                session,
                username=args.username,
                full_name=args.full_name,
                role=UserRole(args.role),
                password=password,
                manager_username=args.manager_username,
                pin_codes=pin_list,
                branch=args.branch,
                region=args.region,
            )
        except ValueError as exc:
            session.rollback()
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    print(
        f"Created user id={user.id} username={user.username} role={user.role.value} "
        f"branch={user.branch or '-'} region={user.region or '-'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
