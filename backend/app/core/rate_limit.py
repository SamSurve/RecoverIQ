"""Proxy-aware sliding-window rate limiter with Redis support and in-memory fallback.

When REDIS_URL is configured and reachable, counters live in Redis using an atomic Lua
sliding-window script so limits hold across multiple app instances. When REDIS_URL is
unset (or temporarily unreachable), the thread-safe in-memory limiter acts as fallback
with the exact same limits and HTTP 429 / Retry-After responses.
"""

from __future__ import annotations

import logging
import math
import threading
import time
import uuid
from collections import deque

from fastapi import HTTPException, Request, status

from app.core.config import Settings
from app.core.redis_client import get_redis_client

logger = logging.getLogger("recoveriq.rate_limit")

_MAX_TRACKED_KEYS = 2_000
_REDIS_KEY_PREFIX = "recoveriq:rl:"

# Atomic sliding-window check in Redis using sorted sets.
# KEYS[1] = bucket key
# ARGV[1] = now_ms, ARGV[2] = window_ms, ARGV[3] = limit, ARGV[4] = unique member
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
local cutoff = now_ms - window_ms

redis.call("ZREMRANGEBYSCORE", key, "-inf", cutoff)
local count = redis.call("ZCARD", key)
if count >= limit then
    local oldest = redis.call("ZRANGE", key, 0, 0, "WITHSCORES")
    local retry_ms = window_ms
    if oldest[2] then
        retry_ms = math.max(1, math.floor((tonumber(oldest[2]) + window_ms) - now_ms))
    end
    return {0, retry_ms}
end

redis.call("ZADD", key, now_ms, member)
redis.call("PEXPIRE", key, window_ms + 1000)
return {1, 0}
"""


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window counter with bounded key cleanup."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int = 60,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for the given rate-limit bucket key."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - window_seconds
        safe_limit = max(1, int(limit))

        with self._lock:
            if len(self._buckets) > _MAX_TRACKED_KEYS:
                stale_keys = [
                    bucket_key
                    for bucket_key, entries in self._buckets.items()
                    if not entries or entries[-1] <= cutoff
                ]
                for stale_key in stale_keys:
                    self._buckets.pop(stale_key, None)

            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= safe_limit:
                retry_after = max(1, int(math.ceil(bucket[0] + window_seconds - ts)))
                return False, retry_after

            bucket.append(ts)
            return True, 0

    def reset(self) -> None:
        """Clear all rate-limit counters (intended for isolated unit tests)."""
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def _check_redis(
    key: str,
    *,
    limit: int,
    window_seconds: int,
    now: float | None = None,
) -> tuple[bool, int] | None:
    """Try checking rate limit in Redis; return None if Redis is disabled or unavailable."""
    client = get_redis_client()
    if client is None:
        return None
    safe_limit = max(1, int(limit))
    window_ms = max(1000, int(window_seconds) * 1000)
    now_ms = int((time.time() if now is None else now) * 1000)
    member = f"{now_ms}:{uuid.uuid4().hex}"
    redis_key = f"{_REDIS_KEY_PREFIX}{key}"
    try:
        raw = client.eval(_SLIDING_WINDOW_LUA, 1, redis_key, now_ms, window_ms, safe_limit, member)
        allowed = bool(int(raw[0]))
        retry_ms = int(raw[1])
        retry_after = 0 if allowed else max(1, int(math.ceil(retry_ms / 1000.0)))
        return allowed, retry_after
    except Exception:
        logger.warning("Redis rate limiter unavailable; falling back to in-memory limiter.")
        return None


def extract_client_ip(request: Request, settings: Settings) -> str:
    """Return the client IP safely, trusting proxy headers ONLY when explicitly enabled."""
    if getattr(settings, "trust_proxy_headers", False):
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            hops = [part.strip() for part in xff.split(",") if part.strip()]
            if hops:
                trusted_count = max(1, int(getattr(settings, "trusted_proxy_count", 1)))
                index = max(0, len(hops) - trusted_count)
                return hops[index]
        real_ip = request.headers.get("x-real-ip", "").strip()
        if real_ip:
            return real_ip

    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def enforce_rate_limit(
    *,
    key: str,
    limit: int,
    window_seconds: int = 60,
    now: float | None = None,
) -> None:
    """Raise HTTP 429 with Retry-After header when the caller exceeds the configured rate limit."""
    redis_result = _check_redis(key, limit=limit, window_seconds=window_seconds, now=now)
    if redis_result is not None:
        allowed, retry_after = redis_result
    else:
        allowed, retry_after = rate_limiter.check(
            key,
            limit=limit,
            window_seconds=window_seconds,
            now=now,
        )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many requests. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )


def reset_rate_limiter() -> None:
    """Reset the in-memory sliding-window rate limiter (and Redis keys if in test mode)."""
    rate_limiter.reset()
