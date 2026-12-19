"""Prometheus business metrics and lightweight async Langfuse Cloud tracer."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from prometheus_client import Counter, Histogram

from src.core.config import Settings
from src.core.logging import get_logger

logger = get_logger(__name__)

CACHE_REQUESTS_TOTAL = Counter(
    "docops_cache_requests_total",
    "Total Redis retrieval cache lookups by outcome",
    labelnames=("outcome",),
)
LLM_FALLBACK_TOTAL = Counter(
    "docops_llm_fallback_total",
    "Total automatic LLM failovers from primary to fallback provider",
    labelnames=("from_provider", "to_provider"),
)
CHAT_TTFT_SECONDS = Histogram(
    "docops_chat_ttft_seconds",
    "Time to first SSE token in seconds for /api/v1/chat/stream",
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0),
)
GUARDRAIL_BLOCKS_TOTAL = Counter(
    "docops_guardrail_blocks_total",
    "Total queries blocked by Prompt Injection / ACL guardrail",
    labelnames=("intent",),
)


def record_cache_outcome(*, hit: bool) -> None:
    CACHE_REQUESTS_TOTAL.labels(outcome="hit" if hit else "miss").inc()


def record_llm_fallback(*, from_provider: str, to_provider: str) -> None:
    LLM_FALLBACK_TOTAL.labels(from_provider=from_provider, to_provider=to_provider).inc()


def record_chat_ttft(seconds: float) -> None:
    CHAT_TTFT_SECONDS.observe(max(0.0, seconds))


def record_guardrail_block(intent: str) -> None:
    GUARDRAIL_BLOCKS_TOTAL.labels(intent=intent).inc()


class LangfuseTracer:
    """Async Langfuse Cloud ingestion tracer (zero-overhead no-op when keys are unset)."""

    def __init__(self, settings: Settings) -> None:
        self._public_key = settings.langfuse_public_key.strip()
        self._secret_key = settings.langfuse_secret_key.strip()
        self._host = settings.langfuse_host.rstrip("/")
        self._client: httpx.AsyncClient | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._public_key and self._secret_key)

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=5.0)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def build_trace_batch(
        self,
        *,
        thread_id: str,
        user_id: str,
        user_role: str,
        query_redacted: str,
        intent: str,
        tools_called: list[str],
        llm_provider: str,
        fallback_used: bool,
        latency_ms: int,
        approval_status: str | None,
    ) -> dict[str, Any]:
        """Build a valid Langfuse Cloud `/api/public/ingestion` batch payload."""
        now_iso = datetime.now(UTC).isoformat()
        trace_id = f"{thread_id}_{uuid.uuid4().hex[:8]}"
        return {
            "batch": [
                {
                    "id": uuid.uuid4().hex,
                    "timestamp": now_iso,
                    "type": "trace-create",
                    "body": {
                        "id": trace_id,
                        "name": f"docops-agent:{intent}",
                        "sessionId": thread_id,
                        "userId": user_id,
                        "input": {"query_redacted": query_redacted, "user_role": user_role},
                        "output": {
                            "intent": intent,
                            "tools_called": tools_called,
                            "approval_status": approval_status,
                        },
                        "metadata": {
                            "llm_provider": llm_provider,
                            "fallback_used": fallback_used,
                            "latency_ms": latency_ms,
                        },
                        "tags": [user_role, intent],
                    },
                }
            ]
        }

    async def trace_chat_turn(
        self,
        *,
        thread_id: str,
        user_id: str,
        user_role: str,
        query_redacted: str,
        intent: str,
        tools_called: list[str],
        llm_provider: str,
        fallback_used: bool,
        latency_ms: int,
        approval_status: str | None,
    ) -> bool:
        """Send trace batch to Langfuse Cloud if enabled; never fails user requests."""
        if not self.enabled:
            return False
        payload = self.build_trace_batch(
            thread_id=thread_id,
            user_id=user_id,
            user_role=user_role,
            query_redacted=query_redacted,
            intent=intent,
            tools_called=tools_called,
            llm_provider=llm_provider,
            fallback_used=fallback_used,
            latency_ms=latency_ms,
            approval_status=approval_status,
        )
        try:
            resp = await self._get_client().post(
                f"{self._host}/api/public/ingestion",
                auth=(self._public_key, self._secret_key),
                json=payload,
            )
            return resp.status_code in (200, 201, 207)
        except Exception as exc:
            logger.warning("langfuse_trace_failed", error=str(exc))
            return False
