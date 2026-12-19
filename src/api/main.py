"""FastAPI gateway entrypoint with request-id logging, Redis rate limiting, and health checks."""

from __future__ import annotations

import asyncio
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator

from src.api.deps import AppContainer, build_container, close_container
from src.api.routes_chat import router as chat_router
from src.api.routes_documents import router as documents_router
from src.core.config import get_settings
from src.core.logging import configure_logging, get_logger, request_id_ctx
from src.db.session import check_db_health

logger = get_logger(__name__)


def create_app(container: AppContainer | None = None) -> FastAPI:
    """Build the FastAPI application; accepts an injected AppContainer for tests."""
    settings = container.settings if container is not None else get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owns_container = container is None
        active = container if container is not None else await build_container(settings)
        app.state.container = active
        try:
            yield
        finally:
            if owns_container:
                await close_container(active)

    app = FastAPI(
        title="DocOps-Agent API",
        version="0.1.0",
        description="Production Agentic Document & Contract Intelligence Gateway",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_context_and_rate_limit(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()

        try:
            rl_headers: dict[str, str] = {}
            if request.url.path.startswith("/api/v1/") and hasattr(request.app.state, "container"):
                active_container: AppContainer = request.app.state.container
                raw_subject = (
                    request.headers.get("X-User-Id")
                    or (request.client.host if request.client else "anonymous")
                )
                subject = raw_subject.strip()[:64] or "anonymous"
                rl = await active_container.rate_limiter.check(subject)
                rl_headers["X-RateLimit-Limit"] = str(rl.limit)
                rl_headers["X-RateLimit-Remaining"] = str(rl.remaining)
                if not rl.allowed:
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": "Rate limit exceeded. Please retry later."},
                        headers={
                            **rl_headers,
                            "Retry-After": str(rl.retry_after_seconds),
                            "X-Request-ID": req_id,
                        },
                    )

            response = await call_next(request)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            response.headers["X-Request-ID"] = req_id
            for key, value in rl_headers.items():
                response.headers[key] = value
            logger.info(
                "http_request",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                latency_ms=elapsed_ms,
            )
            return response
        finally:
            request_id_ctx.reset(token)

    @app.get("/health", tags=["system"])
    async def health_check(request: Request) -> JSONResponse:
        active_container: AppContainer = request.app.state.container
        db_ok = await check_db_health(active_container.session_factory)
        try:
            redis_ok = bool(await active_container.redis.ping())
        except Exception:
            redis_ok = False
        qdrant_ok = await active_container.vector_store.check_health()

        all_ok = db_ok and redis_ok and qdrant_ok
        payload = {
            "status": "ok" if all_ok else "degraded",
            "checks": {
                "postgres": db_ok,
                "redis": redis_ok,
                "qdrant": qdrant_ok,
            },
        }
        return JSONResponse(
            status_code=status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload,
        )

    @app.get("/ui", include_in_schema=False)
    async def serve_demo_ui() -> FileResponse:
        ui_path = Path(__file__).resolve().parent.parent.parent / "ui" / "index.html"
        return FileResponse(ui_path)

    app.include_router(documents_router)
    app.include_router(chat_router)
    Instrumentator(
        should_group_status_codes=False,
        excluded_handlers=["/metrics", "/health"],
    ).instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    cfg = get_settings()
    server = uvicorn.Server(
        uvicorn.Config(
            "src.api.main:app",
            host=cfg.api_host,
            port=cfg.api_port,
        )
    )
    if sys.platform == "win32":
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(server.serve())
