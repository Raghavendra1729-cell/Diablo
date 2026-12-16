import logging

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from starlette.concurrency import run_in_threadpool

from src.api.admin import require_metrics
from src.config import settings
from src.db.pool import get_pool
from src.vectordb.vector_store import check_collection_ready

logger = logging.getLogger(__name__)
router = APIRouter()

BUILD_INFO = Gauge("diablo_build_info", "Always 1; the label is the deployed version", ["version"])
BUILD_INFO.labels(settings.git_sha).set(1)


@router.get("/health")
async def health():
    return {"status": "ok", "service": "api"}


async def check_postgres() -> bool:
    try:
        async with get_pool().connection() as conn:
            await conn.execute("select 1")
        return True
    except Exception as e:
        logger.warning("postgres check failed: %s", e)
        return False


@router.get("/ready")
async def ready():
    chunks = 0
    try:
        exists, chunks = await run_in_threadpool(check_collection_ready)
    except Exception as e:
        logger.warning("qdrant check failed: %s", e)
        exists = False
    qdrant_ok = exists and chunks > 0
    postgres_ok = await check_postgres()
    ok = qdrant_ok and postgres_ok
    body = {
        "ready": ok,
        "checks": {"qdrant": qdrant_ok, "postgres": postgres_ok, "chunks": chunks},
        "features": {
            "booking": settings.booking_enabled,
            "model_direct_fallback": bool(settings.hf_token),
        },
    }
    return JSONResponse(body, status_code=200 if ok else 503)


@router.get("/metrics", dependencies=[Depends(require_metrics)])
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
