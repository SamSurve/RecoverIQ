"""ORM models for shift-gated field agent location tracking (Module 8B)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, Float, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, UTCDateTime, utc_now


class AgentShift(Base):
    """Explicit agent shift window; location pings are accepted ONLY while ended_at is NULL."""

    __tablename__ = "agent_shifts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)

    agent: Mapped[User] = relationship()
    locations: Mapped[list[AgentLocation]] = relationship(back_populates="shift")


class AgentLocation(Base):
    """Single GPS ping recorded during an active agent shift (retention-pruned)."""

    __tablename__ = "agent_locations"
    __table_args__ = (
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_agent_loc_lat_range"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_agent_loc_lng_range"),
        CheckConstraint(
            "accuracy_m IS NULL OR accuracy_m >= 0",
            name="ck_agent_loc_accuracy_nonneg",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("agent_shifts.id"), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, index=True
    )

    agent: Mapped[User] = relationship()
    shift: Mapped[AgentShift] = relationship(back_populates="locations")


from app.models.users import User  # noqa: E402, F401 - resolve forward reference
