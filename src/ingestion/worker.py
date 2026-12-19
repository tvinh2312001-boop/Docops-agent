"""ARQ background worker for async PDF ingestion (MinIO -> Docling -> Qdrant -> Cache)."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from arq.connections import RedisSettings
from qdrant_client import QdrantClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.cache import RetrievalCache
from src.core.config import get_settings
from src.core.logging import configure_logging, get_logger
from src.db.repositories import get_ingestion_job, update_ingestion_job
from src.db.session import create_engine_and_sessionmaker, init_db_schema
from src.ingestion.embeddings import Embedder
from src.ingestion.parser import parse_pdf_bytes
from src.ingestion.storage import S3ObjectStorage, StorageBackend
from src.ingestion.vector_store import QdrantVectorStore

logger = get_logger(__name__)


def _extract_s3_key(storage_uri: str) -> str:
    """Convert `s3://bucket/path/to/file.pdf` to `path/to/file.pdf`."""
    if storage_uri.startswith("s3://"):
        without_scheme = storage_uri[5:]
        _, _, key = without_scheme.partition("/")
        return key
    return storage_uri


async def process_ingestion_job(
    job_id: str,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    storage: StorageBackend,
    vector_store: QdrantVectorStore,
    cache: RetrievalCache,
    parser_backend: Literal["docling", "pypdf"] = "docling",
) -> dict[str, Any]:
    """Execute a single ingestion job with full DB state tracking and cache invalidation."""
    async with session_factory() as session:
        job = await get_ingestion_job(session, job_id)
        if job is None:
            raise ValueError(f"Ingestion job '{job_id}' not found")

        await update_ingestion_job(session, job_id, status="PROCESSING")
        doc_id = job.doc_id
        file_name = job.file_name
        department = job.department
        allowed_roles = list(job.allowed_roles)
        storage_key = _extract_s3_key(job.storage_uri)

    try:
        pdf_bytes = await storage.download_bytes(storage_key)
        chunks = await asyncio.to_thread(parse_pdf_bytes, pdf_bytes, backend=parser_backend)
        count = await vector_store.upsert_chunks(
            doc_id=doc_id,
            file_name=file_name,
            department=department,
            allowed_roles=allowed_roles,
            chunks=chunks,
        )
        await cache.invalidate_roles(allowed_roles)

        async with session_factory() as session:
            await update_ingestion_job(
                session,
                job_id,
                status="COMPLETED",
                chunks_count=count,
                error_message=None,
            )

        logger.info(
            "ingestion_job_completed",
            job_id=job_id,
            doc_id=doc_id,
            chunks_count=count,
            allowed_roles=allowed_roles,
        )
        return {"job_id": job_id, "status": "COMPLETED", "chunks_count": count}
    except Exception as exc:
        async with session_factory() as session:
            await update_ingestion_job(
                session,
                job_id,
                status="FAILED",
                error_message=str(exc)[:1000],
            )
        logger.error("ingestion_job_failed", job_id=job_id, error=str(exc))
        raise


async def ingest_document_job(ctx: dict[str, Any], job_id: str) -> dict[str, Any]:
    """ARQ task entrypoint executed by the background worker."""
    return await process_ingestion_job(
        job_id,
        session_factory=ctx["session_factory"],
        storage=ctx["storage"],
        vector_store=ctx["vector_store"],
        cache=ctx["cache"],
    )


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize shared async clients once per ARQ worker process."""
    settings = get_settings()
    configure_logging(settings.log_level)

    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db_schema(engine)

    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    cache = RetrievalCache(redis_client, ttl_seconds=settings.cache_ttl_seconds)
    storage = S3ObjectStorage(
        endpoint_url=settings.s3_endpoint_url,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
        bucket=settings.s3_bucket,
        region=settings.s3_region,
    )
    await storage.ensure_bucket()

    embedder = Embedder(
        provider=settings.embedding_provider,
        model=settings.embedding_model,
        dim=settings.embedding_dim,
        api_key=settings.gemini_api_key,
        timeout=settings.llm_timeout_seconds,
    )
    qdrant_client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key or None,
    )
    vector_store = QdrantVectorStore(
        qdrant_client,
        embedder,
        collection_name=settings.qdrant_collection,
    )
    await vector_store.ensure_collection()

    ctx["engine"] = engine
    ctx["session_factory"] = session_factory
    ctx["redis"] = redis_client
    ctx["cache"] = cache
    ctx["storage"] = storage
    ctx["vector_store"] = vector_store


async def shutdown(ctx: dict[str, Any]) -> None:
    """Cleanly close worker connections on exit."""
    if "redis" in ctx:
        await ctx["redis"].aclose()
    if "engine" in ctx:
        await ctx["engine"].dispose()


class WorkerSettings:
    """ARQ worker settings (`arq src.ingestion.worker.WorkerSettings`)."""

    functions = [ingest_document_job]
    on_startup = startup
    on_shutdown = shutdown
    max_tries = 3
    retry_jobs = True
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
