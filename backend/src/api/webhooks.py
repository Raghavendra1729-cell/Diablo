import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.services import webhook_service

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_BODY_BYTES = 5 * 1024 * 1024


async def _read_capped(request: Request) -> bytes | None:
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > MAX_BODY_BYTES:
        return None
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            return None
    return bytes(body)


@router.post("/webhooks/github", max_body_size=MAX_BODY_BYTES)
async def github_webhook(request: Request):
    raw = await _read_capped(request)
    if raw is None:
        return JSONResponse({"detail": "Payload too large"}, status_code=413)
    try:
        status, body = await webhook_service.handle(
            request.headers.get("x-github-event", ""),
            request.headers.get("x-github-delivery"),
            raw,
            request.headers.get("x-hub-signature-256"),
        )
    except Exception:
        logger.exception("webhook failed")
        return JSONResponse({"detail": "Could not store the event"}, status_code=500)
    return JSONResponse(body, status_code=status)
