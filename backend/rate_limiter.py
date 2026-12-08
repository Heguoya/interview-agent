"""
In-memory rate limiter for FastAPI endpoints.
Uses a sliding-window counter per IP.
"""

import time
import threading
from collections import defaultdict
from typing import Optional

from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse


class RateLimiter:
    """Thread-safe sliding-window rate limiter."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def is_allowed(self, key: str) -> bool:
        now = time.time()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            # Prune expired timestamps
            self._buckets[key] = [t for t in bucket if t > cutoff]
            if len(self._buckets[key]) >= self.max_requests:
                return False
            self._buckets[key].append(now)
            return True

    def cleanup(self, max_keys: int = 10_000):
        """Remove stale keys to prevent unbounded memory growth."""
        now = time.time()
        cutoff = now - self.window_seconds
        with self._lock:
            keys_to_remove = [
                k for k, v in self._buckets.items()
                if not v or v[-1] <= cutoff
            ]
            for k in keys_to_remove:
                del self._buckets[k]
            # Safety net: if still too many keys, drop oldest entries
            if len(self._buckets) > max_keys:
                sorted_keys = sorted(self._buckets, key=lambda k: self._buckets[k][-1] if self._buckets[k] else 0)
                for k in sorted_keys[: len(self._buckets) - max_keys]:
                    del self._buckets[k]


# ── Global instances ──
_api_limiter = RateLimiter(max_requests=120, window_seconds=60)
_auth_limiter = RateLimiter(max_requests=10, window_seconds=60)


class RedisRateLimiter:
    """Rate limiter backed by a Redis counter with per-window expiry."""

    def __init__(self, redis_client):
        self.redis = redis_client

    async def check(self, key: str, limit: int, window: int) -> bool:
        bucket = f"rate:{key}"
        current = await self.redis.incr(bucket)
        if current == 1:
            await self.redis.expire(bucket, window)
        return current <= limit


async def rate_limit_api(request: Request) -> Optional[JSONResponse]:
    """FastAPI dependency: reject if the client exceeded 120 req/min."""
    redis = getattr(request.app.state, "services", {}).get("redis")
    key = request.client.host if request.client else "unknown"
    if redis is not None:
        allowed = await RedisRateLimiter(redis).check(key, 120, 60)
    else:
        allowed = _api_limiter.is_allowed(key)
    if not allowed:
        raise HTTPException(429, "请求过于频繁，请稍后再试")
    return None


async def rate_limit_auth(request: Request) -> Optional[JSONResponse]:
    """FastAPI dependency: stricter limit for auth endpoints (10/min)."""
    redis = getattr(request.app.state, "services", {}).get("redis")
    key = request.client.host if request.client else "unknown"
    if redis is not None:
        allowed = await RedisRateLimiter(redis).check(key, 10, 60)
    else:
        allowed = _auth_limiter.is_allowed(key)
    if not allowed:
        raise HTTPException(429, "登录请求过于频繁，请稍后再试")
    return None
