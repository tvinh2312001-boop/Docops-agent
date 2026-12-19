"""Redis-backed fixed-window rate limiter for FastAPI endpoints."""

from __future__ import annotations

import time
from dataclasses import dataclass

from redis.asyncio import Redis


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class RateLimiter:
    """Per-user per-minute rate limiter backed by Redis atomic INCR + EXPIRE."""

    def __init__(self, redis_client: Redis, limit_per_minute: int = 20) -> None:
        self._redis = redis_client
        self._limit = limit_per_minute

    async def check(self, subject_id: str) -> RateLimitResult:
        """Consume 1 request token for subject_id in the current 60s window."""
        window = int(time.time() // 60)
        key = f"docops:rl:{subject_id}:{window}"

        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, 65)
            results = await pipe.execute()

        count = int(results[0])
        remaining = max(0, self._limit - count)
        retry_after = max(1, 60 - int(time.time() % 60))
        return RateLimitResult(
            allowed=count <= self._limit,
            limit=self._limit,
            remaining=remaining,
            retry_after_seconds=retry_after,
        )
