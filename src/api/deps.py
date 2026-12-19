"""FastAPI application dependency container and ARQ job enqueuer."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from fastapi import Request
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool
from qdrant_client import QdrantClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.agent.graph import build_agent_graph
from src.agent.llm_router import HybridLLMRouter
from src.core.cache import RetrievalCache
from src.core.config import Settings
from src.core.logging import get_logger
from src.core.observability import LangfuseTracer
from src.core.rate_limit import RateLimiter
from src.db.session import create_engine_and_sessionmaker, init_db_schema
from src.ingestion.embeddings import Embedder
from src.ingestion.storage import S3ObjectStorage, StorageBackend
from src.ingestion.vector_store import QdrantVectorStore
from src.mcp_server.server import MCPToolset

logger = get_logger(__name__)


class JobEnqueuer(Protocol):
    """Queue interface for dispatching background document ingestion jobs."""

    async def enqueue_ingestion(self, job_id: str) -> None: ...

    async def close(self) -> None: ...


class ArqJobEnqueuer:
    """Enqueues ingestion jobs onto Redis for the ARQ worker."""

    def __init__(self, redis_url: str) -> None:
        self._redis_settings = RedisSettings.from_dsn(redis_url)
        self._pool: ArqRedis | None = None

    async def _get_pool(self) -> ArqRedis:
        if self._pool is None:
            self._pool = await create_pool(self._redis_settings)
        return self._pool

    async def enqueue_ingestion(self, job_id: str) -> None:
        pool = await self._get_pool()
        await pool.enqueue_job("ingest_document_job", job_id)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


@dataclass
class AppContainer:
    """Shared infrastructure clients attached to FastAPI app.state."""

    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    readonly_engine: AsyncEngine
    readonly_session_factory: async_sessionmaker[AsyncSession]
    redis: Redis
    cache: RetrievalCache
    rate_limiter: RateLimiter
    storage: StorageBackend
    vector_store: QdrantVectorStore
    enqueuer: JobEnqueuer
    extra: dict[str, Any]


async def build_container(settings: Settings) -> AppContainer:
    """Construct live infrastructure clients for FastAPI lifespan."""
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    readonly_engine, readonly_session_factory = create_engine_and_sessionmaker(
        settings.database_readonly_url
    )
    await init_db_schema(engine)

    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    cache = RetrievalCache(redis_client, ttl_seconds=settings.cache_ttl_seconds)
    rate_limiter = RateLimiter(redis_client, limit_per_minute=settings.rate_limit_per_minute)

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

    enqueuer = ArqJobEnqueuer(settings.redis_url)
    llm_router = HybridLLMRouter(settings)
    toolset = MCPToolset(
        vector_store=vector_store,
        cache=cache,
        readonly_session_factory=readonly_session_factory,
        llm_router=llm_router,
    )

    checkpointer: BaseCheckpointSaver[Any] = MemorySaver()
    pg_pool: AsyncConnectionPool[Any] | None = None
    proactor_cls = getattr(asyncio, "ProactorEventLoop", None)
    is_proactor = proactor_cls is not None and isinstance(
        asyncio.get_running_loop(), proactor_cls
    )
    if settings.database_url.startswith("postgresql") and is_proactor:
        logger.warning(
            "windows_proactor_loop_using_memory_checkpointer",
            hint="Run `python -m src.api.main` on Windows to enable AsyncPostgresSaver",
        )
    elif settings.database_url.startswith("postgresql"):
        pg_conninfo = settings.database_url.replace("+asyncpg", "")
        try:
            pg_pool = AsyncConnectionPool(
                conninfo=pg_conninfo,
                max_size=5,
                kwargs={"autocommit": True, "prepare_threshold": 0},
                open=False,
            )
            await pg_pool.open(wait=True, timeout=5.0)
            pg_saver = AsyncPostgresSaver(pg_pool)
            await pg_saver.setup()
            checkpointer = pg_saver
        except Exception as exc:
            logger.warning("postgres_checkpointer_fallback_to_memory", error=str(exc))
            if pg_pool is not None:
                await pg_pool.close()
                pg_pool = None

    agent_graph = build_agent_graph(
        toolset=toolset,
        llm_router=llm_router,
        settings=settings,
        checkpointer=checkpointer,
    )

    langfuse_tracer = LangfuseTracer(settings)

    return AppContainer(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        readonly_engine=readonly_engine,
        readonly_session_factory=readonly_session_factory,
        redis=redis_client,
        cache=cache,
        rate_limiter=rate_limiter,
        storage=storage,
        vector_store=vector_store,
        enqueuer=enqueuer,
        extra={
            "llm_router": llm_router,
            "mcp_toolset": toolset,
            "agent_graph": agent_graph,
            "pg_checkpoint_pool": pg_pool,
            "langfuse": langfuse_tracer,
        },
    )


async def close_container(container: AppContainer) -> None:
    """Gracefully close live connections on app shutdown."""
    langfuse = container.extra.get("langfuse")
    if langfuse is not None and hasattr(langfuse, "aclose"):
        await langfuse.aclose()
    llm_router = container.extra.get("llm_router")
    if llm_router is not None and hasattr(llm_router, "aclose"):
        await llm_router.aclose()
    pg_pool = container.extra.get("pg_checkpoint_pool")
    if pg_pool is not None:
        await pg_pool.close()
    await container.enqueuer.close()
    await container.redis.aclose()
    await container.engine.dispose()
    await container.readonly_engine.dispose()


def get_container(request: Request) -> AppContainer:
    """FastAPI dependency returning the initialized AppContainer."""
    container: AppContainer = request.app.state.container
    return container
