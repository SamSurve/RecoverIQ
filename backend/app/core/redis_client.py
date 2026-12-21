"""Optional shared Redis client manager for rate limiting, job locks, and public caching."""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

logger = logging.getLogger("recoveriq.redis")

_LOCK = threading.Lock()
_CLIENT: Any | None = None
_CLIENT_URL: str | None = None
_OVERRIDE_ACTIVE = False


def get_redis_url() -> str:
    """Read REDIS_URL from environment (empty string disables Redis)."""
    return os.getenv("REDIS_URL", "").strip()


def get_redis_client() -> Any | None:
    """Return a shared Redis client when REDIS_URL is configured, or None otherwise."""
    global _CLIENT, _CLIENT_URL

    if _OVERRIDE_ACTIVE:
        return _CLIENT

    url = get_redis_url()
    if not url:
        return None

    with _LOCK:
        if _CLIENT is not None and _CLIENT_URL == url:
            return _CLIENT
        try:
            import redis

            _CLIENT = redis.Redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
                health_check_interval=30,
            )
            _CLIENT_URL = url
            return _CLIENT
        except Exception:
            logger.exception("Failed to initialize Redis client; falling back to local mode.")
            _CLIENT = None
            _CLIENT_URL = None
            return None


def ping_redis() -> tuple[bool, str]:
    """Check Redis health for readiness probes without exposing credentials."""
    client = get_redis_client()
    if client is None:
        return True, "disabled"
    try:
        client.ping()
        return True, "ok"
    except Exception as exc:
        return False, type(exc).__name__


def set_redis_client_for_tests(client: Any | None) -> None:
    """Inject a fake or real Redis client during isolated unit tests."""
    global _CLIENT, _CLIENT_URL, _OVERRIDE_ACTIVE
    with _LOCK:
        _CLIENT = client
        _CLIENT_URL = "test://override" if client is not None else None
        _OVERRIDE_ACTIVE = True


def reset_redis_client() -> None:
    """Clear cached Redis client and test override."""
    global _CLIENT, _CLIENT_URL, _OVERRIDE_ACTIVE
    with _LOCK:
        if _CLIENT is not None and not _OVERRIDE_ACTIVE:
            try:
                _CLIENT.close()
            except Exception:
                pass
        _CLIENT = None
        _CLIENT_URL = None
        _OVERRIDE_ACTIVE = False
