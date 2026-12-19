"""Hybrid LLM Router with complexity tiers (light/strong) and automatic Gemini -> Groq fallback."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

import httpx

from src.core.config import Settings
from src.core.logging import get_logger
from src.core.observability import record_llm_fallback

logger = get_logger(__name__)

ComplexityTier = Literal["light", "strong"]
ProviderCaller = Callable[[str, str, str, float], Awaitable[str]]


class LLMRouterError(RuntimeError):
    """Raised when both primary and fallback LLM providers fail."""


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    model: str
    tier: ComplexityTier
    fallback_used: bool
    latency_ms: int


async def _call_gemini(
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout: float,
) -> str:
    if not api_key:
        raise LLMRouterError("GEMINI_API_KEY is not configured")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }
    resp = await client.post(url, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates", [])
    if not candidates:
        raise LLMRouterError("Gemini returned empty candidates")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(str(p.get("text", "")) for p in parts).strip()


async def _call_groq(
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout: float,
) -> str:
    if not api_key:
        raise LLMRouterError("GROQ_API_KEY is not configured")
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = await client.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json=payload,
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    choices = data.get("choices", [])
    if not choices:
        raise LLMRouterError("Groq returned empty choices")
    return str(choices[0]["message"]["content"]).strip()


class HybridLLMRouter:
    """Routes light vs strong tasks to Gemini primary with automatic fallback to Groq."""

    def __init__(
        self,
        settings: Settings,
        *,
        primary_caller: ProviderCaller | None = None,
        fallback_caller: ProviderCaller | None = None,
    ) -> None:
        self._settings = settings
        self._primary_caller = primary_caller
        self._fallback_caller = fallback_caller
        self._http_client: httpx.AsyncClient | None = None
        self.fallback_count: int = 0

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=self._settings.llm_timeout_seconds)
        return self._http_client

    async def aclose(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
            self._http_client = None

    def has_live_provider(self) -> bool:
        """Return True if at least one live API key or injected test caller is available."""
        return bool(
            self._primary_caller
            or self._fallback_caller
            or self._settings.gemini_api_key
            or self._settings.groq_api_key
        )

    def _select_models(self, tier: ComplexityTier) -> tuple[str, str]:
        if tier == "light":
            return self._settings.gemini_model_light, self._settings.groq_model_light
        return self._settings.gemini_model_strong, self._settings.groq_model_strong

    async def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ComplexityTier = "light",
    ) -> LLMResponse:
        """Call primary provider (Gemini) and fail over to Groq on 429/5xx/timeout/auth error."""
        primary_model, fallback_model = self._select_models(tier)
        timeout = self._settings.llm_timeout_seconds
        started = time.perf_counter()

        primary_error: Exception | None = None
        try:
            if self._primary_caller is not None:
                text = await self._primary_caller(
                    primary_model, system_prompt, user_prompt, timeout
                )
            else:
                text = await _call_gemini(
                    self._get_http_client(),
                    self._settings.gemini_api_key,
                    primary_model,
                    system_prompt,
                    user_prompt,
                    timeout,
                )
            return LLMResponse(
                text=text,
                provider="gemini",
                model=primary_model,
                tier=tier,
                fallback_used=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            primary_error = exc
            logger.warning(
                "llm_primary_failed_switching_to_fallback",
                primary_provider="gemini",
                primary_model=primary_model,
                error=str(exc),
            )

        try:
            if self._fallback_caller is not None:
                text = await self._fallback_caller(
                    fallback_model, system_prompt, user_prompt, timeout
                )
            else:
                text = await _call_groq(
                    self._get_http_client(),
                    self._settings.groq_api_key,
                    fallback_model,
                    system_prompt,
                    user_prompt,
                    timeout,
                )
            self.fallback_count += 1
            record_llm_fallback(from_provider="gemini", to_provider="groq")
            logger.info(
                "llm_fallback_succeeded",
                fallback_provider="groq",
                fallback_model=fallback_model,
                fallback_count=self.fallback_count,
            )
            return LLMResponse(
                text=text,
                provider="groq",
                model=fallback_model,
                tier=tier,
                fallback_used=True,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as fallback_exc:
            raise LLMRouterError(
                f"Both primary (gemini: {primary_error}) and fallback (groq: {fallback_exc}) failed"
            ) from fallback_exc
