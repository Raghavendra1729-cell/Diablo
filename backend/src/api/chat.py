import asyncio
import contextlib
import json
import logging

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from src.api.deps import make_context
from src.api.errors import INTERNAL_ERROR, MODEL_UNAVAILABLE, error_code, model_busy_message, rate_limit_message
from src.llm.llm_client import ModelBusy, ModelUnavailable, RateLimited
from src.retrieval.retriever import known_repo_count
from src.schemas import ChatRequest
from src.services import trace_service
from src.services.chat_service import ChatOutcome, answer

logger = logging.getLogger(__name__)
router = APIRouter()

PING_S = 10


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _done_payload(outcome: ChatOutcome) -> dict:
    r = outcome.response
    t = outcome.timings
    return {
        "response": r.response,
        "kind": outcome.kind,
        "ui": r.ui.model_dump(exclude_none=True) if r.ui else None,
        "booking_confirmed": r.booking_confirmed,
        "booking_details": r.booking_details.model_dump() if r.booking_details else None,
        "truncated": r.truncated,
        "tools": [tool["name"] for tool in outcome.tools],
        "searched_repos": known_repo_count() if outcome.context else None,
        "latency_ms": {
            "retrieve": t.get("retrieve", 0),
            "first_token": t.get("first_token"),
            "total": t["total"],
            **{part: t[part] for part in trace_service.PARTS if part in t},
        },
    }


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
    return {"code": code, "message": INTERNAL_ERROR, "retryable": False, "retry_after": None}


@router.post("/v1/chat/stream")
async def chat_stream(body: ChatRequest, request: Request):
    body = body.model_copy(update={"channel": "web"})
    ctx = make_context(request, "web")
    queue: asyncio.Queue = asyncio.Queue()
    writing_sent = False

    async def on_token(text: str):
        await queue.put(("token", {"text": text}))

    async def on_stage(stage: str):
        nonlocal writing_sent
        writing_sent = True
        await queue.put(("status", {"stage": stage}))

    async def run():
        try:
            outcome = await answer(body, ctx, on_token, on_stage)
            trace_service.record(ctx, outcome)
            if not writing_sent:
                await queue.put(("status", {"stage": "writing"}))
            await queue.put(("sources", outcome.sources))
            await queue.put(("done", _done_payload(outcome)))
        except asyncio.CancelledError:
            trace_service.record_error(ctx, "cancelled")
            raise
        except Exception as e:
            code = error_code(e)
            if code == "internal":
                logger.exception("chat stream failed")
            trace_service.record_error(ctx, code)
            await queue.put(("error", _error_event(code, e)))
        finally:
            await queue.put(None)

    async def events():
        yield _sse("meta", {"request_id": ctx.request_id})
        yield _sse("status", {"stage": "retrieving"})
        task = asyncio.create_task(run())
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), PING_S)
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
