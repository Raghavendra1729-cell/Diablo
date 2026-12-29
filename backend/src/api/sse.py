import asyncio
import contextlib
import json
import logging
from typing import Awaitable, Callable

from fastapi import Request
from fastapi.responses import StreamingResponse

from src.api.errors import (
    INTERNAL_ERROR,
    MATCH_ERRORS,
    MODEL_UNAVAILABLE,
    error_code,
    model_busy_message,
    rate_limit_message,
)
from src.llm.llm_client import CallContext, ModelBusy, ModelUnavailable, RateLimited

logger = logging.getLogger(__name__)

Send = Callable[[str, dict | list], Awaitable[None]]


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _error_event(code: str, error: Exception) -> dict:
    if isinstance(error, RateLimited):
        return {
            "code": code,
            "message": rate_limit_message(error.retry_after, error.reason),
            "retryable": error.reason != "budget_exceeded",
            "retry_after": error.retry_after,
            "reason": error.reason,
        }
    if isinstance(error, ModelBusy):
        return {
            "code": code,
            "message": model_busy_message(error.retry_after),
            "retryable": True,
            "retry_after": error.retry_after,
        }
    if isinstance(error, ModelUnavailable):
        return {"code": code, "message": MODEL_UNAVAILABLE, "retryable": True, "retry_after": None}
    if code in MATCH_ERRORS:
        return {"code": code, "message": MATCH_ERRORS[code], "retryable": True, "retry_after": None}
    return {"code": code, "message": INTERNAL_ERROR, "retryable": False, "retry_after": None}


def event_stream(
    request: Request,
    ctx: CallContext,
    first_stage: str,
    work: Callable[[Send], Awaitable[None]],
    record_error: Callable[[CallContext, str], None],
    ping_s: float,
) -> StreamingResponse:
    """Sends meta and the first status, then what work sends. An exception in work becomes the error event.
    Before each event and each ping it asks whether the visitor is still there. If not, work is cancelled,
    and with it the model call it waits for."""
    queue: asyncio.Queue = asyncio.Queue()

    async def send(event: str, data) -> None:
        await queue.put((event, data))

    async def run():
        try:
            await work(send)
        except asyncio.CancelledError:
            record_error(ctx, "cancelled")
            raise
        except Exception as e:
            code = error_code(e)
            if code == "internal":
                logger.exception("%s stream failed", ctx.channel)
            record_error(ctx, code)
            await send("error", _error_event(code, e))
        finally:
            await queue.put(None)

    async def events():
        yield _sse("meta", {"request_id": ctx.request_id})
        yield _sse("status", {"stage": first_stage})
        task = asyncio.create_task(run())
        try:
            while not await request.is_disconnected():
                try:
                    item = await asyncio.wait_for(queue.get(), ping_s)
                except TimeoutError:
                    yield ": still working\n\n"
                    continue
                if item is None:
                    break
                yield _sse(*item)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
