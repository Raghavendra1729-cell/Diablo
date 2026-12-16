import logging

from fastapi import APIRouter, HTTPException

from src.services import live_service, status_service, trace_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/v1/index/status")
async def index_status():
    return await status_service.index_status()


@router.get("/v1/status")
async def status():
    return await status_service.status()


@router.get("/v1/live")
async def live():
    return await live_service.live_view()


@router.get("/v1/trace/{request_id}")
async def trace(request_id: str):
    try:
        found = await trace_service.get_trace(request_id)
    except Exception as e:
        logger.warning("trace lookup failed: %s", e)
        raise HTTPException(503, "Traces are unavailable right now.")
    if found is None:
        raise HTTPException(404, "No such trace")
    return found
