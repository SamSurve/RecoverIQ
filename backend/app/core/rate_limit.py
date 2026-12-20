"""Proxy-aware in-memory sliding-window rate limiter (single-instance).

Deployment note: this limiter keeps state in process memory and is suitable for
single-instance demo/pilot deployments only. Multi-instance deployments require
a shared store such as Redis (planned for the deployment and scale module).
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from fastapi import HTTPException, Request, status

from app.core.config import Settings

_MAX_TRACKED_KEYS = 2_000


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
    """Reset the module-level sliding-window rate limiter."""
    rate_limiter.reset()
