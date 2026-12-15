import logging

from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.concurrency import run_in_threadpool

from src.api.admin import require_admin
from src.config import settings
from src.db.pool import get_pool
from src.vectordb.vector_store import check_collection_ready

logger = logging.getLogger(__name__)
router = APIRouter()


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
            "booking": bool(settings.cal_api_key),
            "model_direct_fallback": bool(settings.hf_token),
        },
    }
    return JSONResponse(body, status_code=200 if ok else 503)


@router.get("/metrics")
async def metrics(x_admin_key: str = Header("")):
    if settings.admin_key:
        require_admin(x_admin_key)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
