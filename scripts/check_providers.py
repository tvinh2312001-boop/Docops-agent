"""Optional smoke-check script for live Gemini, Groq, and Langfuse Cloud API keys."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.core.config import get_settings


async def check_providers() -> dict[str, str]:
    settings = get_settings()
    results: dict[str, str] = {}

    async with httpx.AsyncClient(timeout=10.0) as client:
        if settings.gemini_api_key:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{settings.gemini_model_light}:generateContent?key={settings.gemini_api_key}"
            )
            try:
                resp = await client.post(
                    url,
                    json={"contents": [{"parts": [{"text": "Reply OK"}]}]},
                )
                results["gemini"] = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                results["gemini"] = f"ERROR ({type(exc).__name__})"
        else:
            results["gemini"] = "SKIPPED (GEMINI_API_KEY not set)"

        if settings.groq_api_key:
            try:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                    json={
                        "model": settings.groq_model_light,
                        "messages": [{"role": "user", "content": "Reply OK"}],
                        "max_tokens": 5,
                    },
                )
                results["groq"] = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                results["groq"] = f"ERROR ({type(exc).__name__})"
        else:
            results["groq"] = "SKIPPED (GROQ_API_KEY not set)"

        if settings.langfuse_public_key and settings.langfuse_secret_key:
            try:
                resp = await client.get(
                    f"{settings.langfuse_host.rstrip('/')}/api/public/health",
                    auth=(settings.langfuse_public_key, settings.langfuse_secret_key),
                )
                results["langfuse"] = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                results["langfuse"] = f"ERROR ({type(exc).__name__})"
        else:
            results["langfuse"] = "SKIPPED (LANGFUSE keys not set)"

    return results


def main() -> None:
    report = asyncio.run(check_providers())
    for provider, status in report.items():
        print(f"{provider:10s}: {status}")


if __name__ == "__main__":
    main()
