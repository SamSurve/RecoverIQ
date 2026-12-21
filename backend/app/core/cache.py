"""Optional Redis cache strictly for read-only, role-independent public reference data.

NEVER cache borrower PII, case lists, dashboards, tokens, or role-specific responses here.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from app.core.redis_client import get_redis_client

logger = logging.getLogger("recoveriq.cache")

DEFAULT_PUBLIC_CACHE_TTL_SECONDS = 3600


def _cache_ttl() -> int:
    raw = os.getenv("PUBLIC_CACHE_TTL_SECONDS", "").strip()
    if not raw:
        return DEFAULT_PUBLIC_CACHE_TTL_SECONDS
    try:
        return max(30, int(raw))
    except ValueError:
        return DEFAULT_PUBLIC_CACHE_TTL_SECONDS


def get_public_json(key: str) -> Any | None:
    """Read a cached non-PII, role-independent JSON object from Redis when available."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        raw = client.get(f"recoveriq:public:{key}")
        if not raw:
            return None
        return json.loads(raw)
    except Exception:
        logger.debug("Public cache read failed for key=%s; ignoring.", key)
        return None


def set_public_json(key: str, value: Any, *, ttl_seconds: int | None = None) -> None:
    """Store a non-PII, role-independent JSON object in Redis when available."""
    client = get_redis_client()
    if client is None:
        return
    try:
        ttl = ttl_seconds if ttl_seconds is not None else _cache_ttl()
        client.set(
            f"recoveriq:public:{key}",
            json.dumps(value, separators=(",", ":")),
            ex=max(30, int(ttl)),
        )
    except Exception:
        logger.debug("Public cache write failed for key=%s; ignoring.", key)
