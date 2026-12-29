import asyncio
import contextlib
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from src.api import admin, calendar, chat, health, job_stats, match, status, voice, webhooks
from src.api.assets import BuiltAssets
from src.api.errors import validation_error_handler
from src.api.middleware import RequestContextMiddleware
from src.config import settings, validate_env
from src.logging_setup import setup_logging

setup_logging(settings.log_level)
logger = logging.getLogger(__name__)

API_PREFIXES = ("v1/", "webhooks/", "admin/", "chat/completions")
API_PATHS = ("health", "ready", "metrics")
MAX_BODY_BYTES = 1024 * 1024


async def apply_migrations(pool) -> None:
    """In production a failed migration stops the app (the container exits, deploy.sh sees it and rolls back),
    because running new code on an old schema is worse than not running. Elsewhere it is a warning, so the
    API still comes up for work that needs no database."""
    from src.db.migrate import run_migrations

    try:
        await run_migrations(pool)
    except Exception as e:
        if settings.production:
            logger.error("migrations failed, refusing to start: %s", e)
            raise
        logger.warning("could not run migrations, is Postgres up? %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from src.embeddings.embedder import embed_query, embed_query_sparse
    from src.indexing.github import close_client as close_github_client
    from src.llm.llm_client import close_clients
    from src.tools.calendar_tools import close_http_client
    from src.tools.live_common import close_client as close_live_client
    from src.db import pool as db
    from src.indexing.worker import run_forever

    validate_env()
    await db.open_pool()
    await apply_migrations(db.get_pool())
    try:
        # A real query, not only loading: the first run of a model is slower than the ones after it.
        await run_in_threadpool(embed_query, "warm up")
        await run_in_threadpool(embed_query_sparse, "warm up")
    except Exception as e:
        logger.warning("could not warm the embedding models: %s", e)
    worker = asyncio.create_task(run_forever(db.get_pool())) if settings.worker_enabled else None
    yield
    if worker:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker
    await db.close_pool()
    await close_clients()
    await close_http_client()
    await close_live_client()
    await close_github_client()


app = FastAPI(title="Diablo API", lifespan=lifespan, max_body_size=MAX_BODY_BYTES)
if settings.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
        expose_headers=["X-Request-Id", "Retry-After"],
    )
app.add_middleware(RequestContextMiddleware)
app.add_exception_handler(RequestValidationError, validation_error_handler)

for module in (health, chat, match, voice, calendar, status, webhooks, admin, job_stats):
    app.include_router(module.router)

frontend_dist = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chat-ui", "dist")
if os.path.isdir(frontend_dist):
    app.mount("/assets", BuiltAssets(directory=os.path.join(frontend_dist, "assets")), name="assets")

    @app.api_route("/favicon.svg", methods=["GET", "HEAD"], include_in_schema=False)
    async def favicon():
        return FileResponse(os.path.join(frontend_dist, "favicon.svg"), media_type="image/svg+xml")

    @app.api_route("/preview.png", methods=["GET", "HEAD"], include_in_schema=False)
    async def link_preview():
        return FileResponse(os.path.join(frontend_dist, "preview.png"), media_type="image/png")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_ui(full_path: str):
        if full_path.startswith(API_PREFIXES) or full_path in API_PATHS:
            raise HTTPException(404, "Not Found")
        return FileResponse(
            os.path.join(frontend_dist, "index.html"),
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Content-Security-Policy": "img-src 'self' data:",
            },
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=settings.port)
