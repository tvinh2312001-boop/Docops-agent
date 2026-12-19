"""Dense (Gemini API or offline deterministic hash) and Sparse (BM25-style) embeddings."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter
from typing import Literal

import httpx

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def tokenize_text(text: str) -> list[str]:
    """Unicode-normalized tokenizer supporting Vietnamese diacritics and English terms."""
    normalized = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    stripped = stripped.replace("đ", "d")
    return _TOKEN_RE.findall(stripped)


def compute_sparse_vector(text: str, vocab_size: int = 65536) -> tuple[list[int], list[float]]:
    """Compute a deterministic sparse TF vector for Qdrant BM25/IDF hybrid retrieval."""
    tokens = tokenize_text(text)
    if not tokens:
        return [], []
    counts = Counter(tokens)
    bucket_weights: dict[int, float] = {}
    for token, tf in counts.items():
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest, "big") % vocab_size
        # Sublinear TF scaling prevents long passages from dominating sparse score
        bucket_weights[idx] = bucket_weights.get(idx, 0.0) + (1.0 + math.log(tf))
    indices = sorted(bucket_weights)
    values = [bucket_weights[i] for i in indices]
    return indices, values


def _hash_dense_vector(text: str, dim: int) -> list[float]:
    """Deterministic feature-hashing dense vector (words + char 3-grams) for offline dev/tests."""
    tokens = tokenize_text(text)
    vec = [0.0] * dim
    features: list[str] = list(tokens)
    for token in tokens:
        if len(token) >= 4:
            for i in range(len(token) - 2):
                features.append(f"g:{token[i : i + 3]}")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        return [v / norm for v in vec]
    return vec


class Embedder:
    """Unified dense + sparse embedder supporting Gemini Embedding API or local_hash."""

    def __init__(
        self,
        *,
        provider: Literal["gemini", "local_hash"] = "local_hash",
        model: str = "text-embedding-004",
        dim: int = 384,
        api_key: str = "",
        timeout: float = 15.0,
    ) -> None:
        self._provider = provider
        self._model = model
        self._dim = dim
        self._api_key = api_key
        self._timeout = timeout
        self._http_client: httpx.AsyncClient | None = None

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=self._timeout)
        return self._http_client

    async def aclose(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
            self._http_client = None

    @property
    def dim(self) -> int:
        return self._dim

    async def embed_dense(self, text: str) -> list[float]:
        if self._provider == "gemini" and self._api_key:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self._model}:embedContent?key={self._api_key}"
            )
            payload = {
                "content": {"parts": [{"text": text[:8000]}]},
                "outputDimensionality": self._dim,
            }
            client = self._get_http_client()
            resp = await client.post(url, json=payload, timeout=self._timeout)
            resp.raise_for_status()
            values: list[float] = resp.json()["embedding"]["values"]
            return values
        return _hash_dense_vector(text, self._dim)

    def embed_sparse(self, text: str) -> tuple[list[int], list[float]]:
        return compute_sparse_vector(text)
