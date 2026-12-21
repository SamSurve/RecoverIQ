"""Liveness and readiness probes for Docker, Kubernetes, and load balancers."""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.core.database import engine
from app.core.redis_client import ping_redis

router = APIRouter(tags=["health"])


@router.get("/health")
def liveness() -> dict[str, str]:
    """Fast liveness probe confirming the API process is running."""
    return {"status": "ok"}


@router.get("/ready")
def readiness(response: Response) -> dict[str, object]:
    """Readiness probe verifying database connectivity and optional Redis health."""
    db_ok = False
    db_status = "error"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
        db_status = "ok"
    except Exception as exc:
        db_status = type(exc).__name__

    redis_ok, redis_status = ping_redis()
    ready = db_ok and redis_ok
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "not_ready",
        "database": db_status,
        "redis": redis_status,
    }
