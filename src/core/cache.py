"""Redis retrieval cache keyed by (version, role, normalized query) with O(1) invalidation."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from redis.asyncio import Redis

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_query(query: str) -> str:
    """Canonicalize whitespace and casing for consistent cache keys."""
    return _WHITESPACE_RE.sub(" ", query.strip().lower())


class RetrievalCache:
    """Role-scoped Redis cache with version-bump invalidation per role."""

    def __init__(self, redis_client: Redis, ttl_seconds: int = 600) -> None:
        self._redis = redis_client
        self._ttl_seconds = ttl_seconds

    @staticmethod
    def _version_key(role: str) -> str:
        return f"docops:cache:ver:{role}"

    async def get_role_version(self, role: str) -> int:
        raw = await self._redis.get(self._version_key(role))
        if raw is None:
            return 1
        return int(raw)

    async def _build_key(
        self,
        role: str,
        query: str,
        top_k: int,
        version: int | None = None,
    ) -> str:
        resolved_version = version if version is not None else await self.get_role_version(role)
        normalized = normalize_query(query)
        digest = hashlib.sha256(f"{role}|{top_k}|{normalized}".encode()).hexdigest()
        return f"docops:cache:search:v{resolved_version}:{role}:{digest}"

    async def get(
        self,
        role: str,
        query: str,
        top_k: int,
        version: int | None = None,
    ) -> list[dict[str, Any]] | None:
        """Return cached search hits or None on miss."""
        key = await self._build_key(role, query, top_k, version=version)
        raw = await self._redis.get(key)
        if raw is None:
            return None
        parsed: list[dict[str, Any]] = json.loads(raw)
        return parsed

    async def set(
        self,
        role: str,
        query: str,
        top_k: int,
        results: list[dict[str, Any]],
        version: int | None = None,
    ) -> None:
        """Store search results under role-scoped versioned key with TTL."""
        key = await self._build_key(role, query, top_k, version=version)
        payload = json.dumps(results, ensure_ascii=False)
        await self._redis.set(key, payload, ex=self._ttl_seconds)

    async def invalidate_roles(self, roles: list[str] | tuple[str, ...]) -> None:
        """Invalidate cached search results for all affected roles in O(len(roles))."""
        if not roles:
            return
        async with self._redis.pipeline(transaction=True) as pipe:
            for role in set(roles):
                pipe.incr(self._version_key(role))
            await pipe.execute()
