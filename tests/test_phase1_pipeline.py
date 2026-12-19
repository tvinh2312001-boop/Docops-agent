"""Phase 1 tests: async upload, ARQ worker, ACL isolation, Redis cache, and rate limiting."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import fakeredis.aioredis
import httpx
import pytest
from qdrant_client import QdrantClient

from src.api.deps import AppContainer
from src.api.main import create_app
from src.core.cache import RetrievalCache
from src.core.config import Settings
from src.core.rate_limit import RateLimiter
from src.db.session import create_engine_and_sessionmaker, init_db_schema
from src.ingestion.embeddings import Embedder
from src.ingestion.vector_store import QdrantVectorStore
from src.ingestion.worker import process_ingestion_job

REPO_ROOT = Path(__file__).resolve().parent.parent
MOCK_DOCS_DIR = REPO_ROOT / "data" / "mock_docs"


class InMemoryStorage:
    """In-memory S3 stub implementing StorageBackend for fast deterministic tests."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def ensure_bucket(self) -> None:
        return None

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/pdf",
    ) -> str:
        self.objects[key] = data
        return f"s3://test-bucket/{key}"

    async def download_bytes(self, key: str) -> bytes:
        return self.objects[key]


class RecordingEnqueuer:
    """Captures ARQ enqueued job IDs so tests verify non-blocking enqueue behavior."""

    def __init__(self) -> None:
        self.job_ids: list[str] = []

    async def enqueue_ingestion(self, job_id: str) -> None:
        self.job_ids.append(job_id)

    async def close(self) -> None:
        return None


@pytest.fixture
async def phase1_env(
    tmp_path: Path,
) -> AsyncIterator[tuple[AppContainer, RecordingEnqueuer, httpx.AsyncClient]]:
    settings = Settings(_env_file=None, rate_limit_per_minute=20)  # type: ignore[call-arg]
    db_file = tmp_path / "test_phase1.db"
    engine, session_factory = create_engine_and_sessionmaker(f"sqlite+aiosqlite:///{db_file}")
    await init_db_schema(engine)

    fake_redis: Any = fakeredis.aioredis.FakeRedis(decode_responses=True)
    cache = RetrievalCache(fake_redis, ttl_seconds=600)
    rate_limiter = RateLimiter(fake_redis, limit_per_minute=settings.rate_limit_per_minute)
    storage = InMemoryStorage()
    embedder = Embedder(provider="local_hash", dim=384)
    qdrant_client = QdrantClient(location=":memory:")
    vector_store = QdrantVectorStore(qdrant_client, embedder, collection_name="enterprise_docs")
    enqueuer = RecordingEnqueuer()

    container = AppContainer(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        readonly_engine=engine,
        readonly_session_factory=session_factory,
        redis=fake_redis,
        cache=cache,
        rate_limiter=rate_limiter,
        storage=storage,
        vector_store=vector_store,
        enqueuer=enqueuer,
        extra={},
    )
    app = create_app(container=container)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield container, enqueuer, client

    await fake_redis.aclose()
    await engine.dispose()


async def test_health_endpoint_returns_ok(
    phase1_env: tuple[AppContainer, RecordingEnqueuer, httpx.AsyncClient],
) -> None:
    _, _, client = phase1_env
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["checks"] == {"postgres": True, "redis": True, "qdrant": True}


async def test_concurrent_async_uploads_are_non_blocking_and_worker_completes(
    phase1_env: tuple[AppContainer, RecordingEnqueuer, httpx.AsyncClient],
) -> None:
    container, enqueuer, client = phase1_env
    pdf_files = sorted(MOCK_DOCS_DIR.glob("*.pdf"))[:5]
    assert len(pdf_files) == 5

    async def upload_one(pdf_path: Path) -> httpx.Response:
        return await client.post(
            "/api/v1/documents/upload",
            data={"department": "legal", "allowed_roles": "legal,procurement,admin"},
            files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
            headers={"X-User-Id": "uploader-1"},
        )

    responses = await asyncio.gather(*(upload_one(p) for p in pdf_files))
    for resp in responses:
        assert resp.status_code == 202
        assert resp.json()["status"] == "PENDING"
    assert len(enqueuer.job_ids) == 5

    # Run background worker function on first job and check job status transition
    first_job_id = enqueuer.job_ids[0]
    result = await process_ingestion_job(
        first_job_id,
        session_factory=container.session_factory,
        storage=container.storage,
        vector_store=container.vector_store,
        cache=container.cache,
        parser_backend="pypdf",
    )
    assert result["status"] == "COMPLETED"
    assert result["chunks_count"] >= 1

    status_resp = await client.get(f"/api/v1/jobs/{first_job_id}", headers={"X-User-Id": "u1"})
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "COMPLETED"
    assert status_resp.json()["chunks_count"] == result["chunks_count"]


async def test_upload_rejects_non_pdf_payload(
    phase1_env: tuple[AppContainer, RecordingEnqueuer, httpx.AsyncClient],
) -> None:
    _, _, client = phase1_env
    resp = await client.post(
        "/api/v1/documents/upload",
        data={"department": "legal", "allowed_roles": "legal"},
        files={"file": ("evil.pdf", b"NOT_A_PDF_HEADER", "application/pdf")},
        headers={"X-User-Id": "u-bad"},
    )
    assert resp.status_code == 400


async def test_acl_isolation_hr_cannot_access_legal_contracts_and_vice_versa(
    phase1_env: tuple[AppContainer, RecordingEnqueuer, httpx.AsyncClient],
) -> None:
    container, enqueuer, client = phase1_env

    legal_pdf = MOCK_DOCS_DIR / "01_HopDong_ABC_2026.pdf"
    hr_pdf = MOCK_DOCS_DIR / "09_ChinhSach_NhanSu_HR_2026.pdf"

    r_legal = await client.post(
        "/api/v1/documents/upload",
        data={
            "department": "legal",
            "allowed_roles": "legal,procurement,admin",
            "doc_id": "cnt_2026_abc_01",
        },
        files={"file": (legal_pdf.name, legal_pdf.read_bytes(), "application/pdf")},
        headers={"X-User-Id": "u-acl"},
    )
    r_hr = await client.post(
        "/api/v1/documents/upload",
        data={
            "department": "hr",
            "allowed_roles": "hr,admin",
            "doc_id": "pol_2026_hr_01",
        },
        files={"file": (hr_pdf.name, hr_pdf.read_bytes(), "application/pdf")},
        headers={"X-User-Id": "u-acl"},
    )
    assert r_legal.status_code == 202
    assert r_hr.status_code == 202

    for jid in enqueuer.job_ids:
        await process_ingestion_job(
            jid,
            session_factory=container.session_factory,
            storage=container.storage,
            vector_store=container.vector_store,
            cache=container.cache,
            parser_backend="pypdf",
        )

    # HR user searches for ABC contract penalty -> MUST NOT see legal document
    hr_search = await client.post(
        "/api/v1/search",
        json={"query": "ABC Corp phạt 15% hợp đồng", "user_role": "hr", "top_k": 5},
        headers={"X-User-Id": "hr-user"},
    )
    assert hr_search.status_code == 200
    hr_doc_ids = {hit["doc_id"] for hit in hr_search.json()["results"]}
    assert "cnt_2026_abc_01" not in hr_doc_ids

    # Legal user searches for ABC contract -> MUST see legal contract with page citations
    legal_search = await client.post(
        "/api/v1/search",
        json={"query": "ABC Corp phạt 15% hợp đồng", "user_role": "legal", "top_k": 5},
        headers={"X-User-Id": "legal-user"},
    )
    assert legal_search.status_code == 200
    legal_hits = legal_search.json()["results"]
    assert any(hit["doc_id"] == "cnt_2026_abc_01" for hit in legal_hits)
    assert all(hit["doc_id"] != "pol_2026_hr_01" for hit in legal_hits)


async def test_redis_cache_hit_miss_and_invalidation_on_new_ingestion(
    phase1_env: tuple[AppContainer, RecordingEnqueuer, httpx.AsyncClient],
) -> None:
    container, enqueuer, client = phase1_env
    legal_pdf = MOCK_DOCS_DIR / "01_HopDong_ABC_2026.pdf"

    await client.post(
        "/api/v1/documents/upload",
        data={
            "department": "legal",
            "allowed_roles": "legal,admin",
            "doc_id": "cnt_2026_abc_01",
        },
        files={"file": (legal_pdf.name, legal_pdf.read_bytes(), "application/pdf")},
        headers={"X-User-Id": "u-cache"},
    )
    await process_ingestion_job(
        enqueuer.job_ids[-1],
        session_factory=container.session_factory,
        storage=container.storage,
        vector_store=container.vector_store,
        cache=container.cache,
        parser_backend="pypdf",
    )

    payload = {"query": "Điều 8 phạt vi phạm ABC Corp", "user_role": "legal", "top_k": 5}
    first = await client.post("/api/v1/search", json=payload, headers={"X-User-Id": "u-cache"})
    assert first.status_code == 200
    assert first.json()["cache_hit"] is False

    second = await client.post("/api/v1/search", json=payload, headers={"X-User-Id": "u-cache"})
    assert second.status_code == 200
    assert second.json()["cache_hit"] is True
    assert second.json()["results"] == first.json()["results"]

    # Invalidate legal cache via role version bump -> next search must miss cache
    await container.cache.invalidate_roles(["legal"])
    third = await client.post("/api/v1/search", json=payload, headers={"X-User-Id": "u-cache"})
    assert third.status_code == 200
    assert third.json()["cache_hit"] is False


async def test_rate_limiter_enforces_per_user_quota(
    phase1_env: tuple[AppContainer, RecordingEnqueuer, httpx.AsyncClient],
) -> None:
    container, _, client = phase1_env
    container.rate_limiter = RateLimiter(container.redis, limit_per_minute=3)

    statuses: list[int] = []
    for _ in range(4):
        resp = await client.post(
            "/api/v1/search",
            json={"query": "SLA", "user_role": "legal", "top_k": 2},
            headers={"X-User-Id": "burst-user"},
        )
        statuses.append(resp.status_code)

    assert statuses == [200, 200, 200, 429]
