"""Idempotent DEMO-ONLY seed script populating active shifts and recent pings for the live map.

Refuses to run when ENVIRONMENT is production. Pass --cleanup to remove seeded demo shift rows.
"""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import engine, init_db, utc_now  # noqa: E402
from app.models.tracking import AgentLocation, AgentShift  # noqa: E402
from app.models.users import User  # noqa: E402

# DEMO ONLY approximate points near assigned pin codes (411030, 422001, 400050).
DEMO_AGENT_PINGS = {
    "agent1": [
        (18.5100, 73.8438, 12.0, 20),  # 20 min ago
        (18.5108, 73.8451, 10.0, 10),  # 10 min ago
        (18.5112, 73.8460, 8.0, 2),    # 2 min ago (LIVE)
    ],
    "agent2": [
        (20.0059, 73.7892, 15.0, 15),
        (20.0066, 73.7908, 9.0, 3),    # 3 min ago (LIVE)
    ],
    "agent3": [
        (19.0592, 72.8288, 14.0, 26),
        (19.0599, 72.8301, 11.0, 14),  # 14 min ago (STALE > 10 min)
    ],
}


def seed_demo_activity(session: Session) -> dict[str, int]:
    """Ensure active shifts exist for agent1/2/3 and insert recent illustrative pings if empty."""
    now = utc_now()
    shifts_created = 0
    pings_created = 0

    for username, points in DEMO_AGENT_PINGS.items():
        agent = session.query(User).filter_by(username=username).first()
        if agent is None:
            continue

        shift = (
            session.query(AgentShift)
            .filter(AgentShift.agent_id == agent.id, AgentShift.ended_at.is_(None))
            .order_by(AgentShift.id.desc())
            .first()
        )
        if shift is None:
            earliest_min = max(pt[3] for pt in points) + 5
            shift = AgentShift(
                agent_id=agent.id,
                started_at=now - timedelta(minutes=earliest_min),
                ended_at=None,
            )
            session.add(shift)
            session.flush()
            shifts_created += 1

        existing_pings = (
            session.query(AgentLocation)
            .filter(AgentLocation.shift_id == shift.id)
            .count()
        )
        if existing_pings == 0:
            for lat, lng, acc, minutes_ago in points:
                session.add(
                    AgentLocation(
                        agent_id=agent.id,
                        shift_id=shift.id,
                        latitude=lat,
                        longitude=lng,
                        accuracy_m=acc,
                        recorded_at=now - timedelta(minutes=minutes_ago),
                    )
                )
                pings_created += 1

    session.commit()
    return {"shifts_created": shifts_created, "pings_created": pings_created}


def cleanup_demo_activity(session: Session) -> dict[str, int]:
    """Remove all agent_locations and agent_shifts for demo agents (agent1/2/3)."""
    agents = (
        session.query(User)
        .filter(User.username.in_(list(DEMO_AGENT_PINGS.keys())))
        .all()
    )
    agent_ids = [a.id for a in agents]
    if not agent_ids:
        return {"locations_deleted": 0, "shifts_deleted": 0}

    locs = (
        session.query(AgentLocation)
        .filter(AgentLocation.agent_id.in_(agent_ids))
        .delete(synchronize_session=False)
    )
    shifts = (
        session.query(AgentShift)
        .filter(AgentShift.agent_id.in_(agent_ids))
        .delete(synchronize_session=False)
    )
    session.commit()
    return {"locations_deleted": int(locs), "shifts_deleted": int(shifts)}


def main() -> None:
    parser = argparse.ArgumentParser(description="DEMO ONLY live shift & location seed script.")
    parser.add_argument("--cleanup", action="store_true", help="Remove demo shifts and pings.")
    args = parser.parse_args()

    settings = get_settings()
    if settings.is_production:
        print("Refusing to run demo_activity.py when ENVIRONMENT is production.", file=sys.stderr)
        sys.exit(1)

    init_db(engine)
    with Session(bind=engine) as session:
        if args.cleanup:
            summary = cleanup_demo_activity(session)
            print(f"DEMO ONLY cleanup complete: {summary}")
        else:
            summary = seed_demo_activity(session)
            print(f"DEMO ONLY activity seed complete: {summary}")


if __name__ == "__main__":
    main()
