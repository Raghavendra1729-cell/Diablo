import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError

from src.api.deps import make_context, vapi_authenticated
from src.api.errors import SPOKEN_GREETING, SPOKEN_REPEAT, SPOKEN_SLOW, error_code, spoken_error
from src.config import settings
from src.llm.output_parser import VoiceMarkdownStripper, strip_voice_markdown
from src.schemas import MAX_ANSWER_CHARS, MAX_QUESTION_CHARS, ChatRequest, Message
from src.services import trace_service
from src.services.chat_service import answer

logger = logging.getLogger(__name__)
router = APIRouter()

MODEL_NAME = "custom-vapi-backend"
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _completion(text: str) -> dict:
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": MODEL_NAME,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
    }


def _chunk(chunk_id: str, created: int, delta: dict, finish: str | None = None) -> str:
    body = {
        "id": chunk_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": MODEL_NAME,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    return f"data: {json.dumps(body)}\n\n"


async def _sse(pieces: AsyncIterator[str]):
    chunk_id, created = f"chatcmpl-{uuid.uuid4().hex}", int(time.time())
    yield _chunk(chunk_id, created, {"role": "assistant"})
    async for piece in pieces:
        if piece:
            yield _chunk(chunk_id, created, {"content": piece})
    yield _chunk(chunk_id, created, {}, "stop")
    yield "data: [DONE]\n\n"


def _stream(pieces: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(_sse(pieces), media_type="text/event-stream", headers=SSE_HEADERS)


async def _once(text: str):
    yield text


def _reply(text: str, stream: bool):
    return _stream(_once(text)) if stream else _completion(text)


def _failed(ctx, error: Exception) -> str:
    code = error_code(error)
    if code == "internal":
        logger.error("voice chat failed", exc_info=error)
    trace_service.record_error(ctx, code)
    return spoken_error(error)


def _timed_out(ctx) -> None:
    """The caller has waited the whole turn deadline. Without this a slow turn would leave no log line, no trace
    and no count, because the answer task is cancelled and never reports by itself."""
    logger.warning("voice turn passed the deadline of %ss", settings.voice_turn_deadline_s)
    trace_service.record_error(ctx, "timeout")


async def _next(queue: asyncio.Queue, deadline: float):
    left = deadline - asyncio.get_running_loop().time()
    try:
        return await asyncio.wait_for(queue.get(), max(left, 0))
    except asyncio.TimeoutError:
        return None


async def _spoken_turn(chat_req: ChatRequest, ctx) -> AsyncIterator[str]:
    queue: asyncio.Queue = asyncio.Queue()

    async def on_token(text: str):
        await queue.put(("token", text))

    async def run():
        try:
            await queue.put(("done", await answer(chat_req, ctx, on_token)))
        except Exception as e:
            await queue.put(("error", e))

    task = asyncio.create_task(run())
    deadline = asyncio.get_running_loop().time() + settings.voice_turn_deadline_s
    stripper = VoiceMarkdownStripper()
    spoken = False
    try:
        while True:
            item = await _next(queue, deadline)
            if item is None:
                _timed_out(ctx)
                if not spoken:
                    yield SPOKEN_SLOW
                return
            kind, value = item
            if kind == "token":
                text = stripper.feed(value)
                spoken = spoken or bool(text.strip())
                yield text
                continue
            if kind == "done":
                try:
                    trace_service.record(ctx, value)
                except Exception:
                    logger.exception("could not record the voice trace")
                text = stripper.finish() if spoken else strip_voice_markdown(value.response.response)
            else:
                # The error is always logged and counted; it is only spoken when nothing was said yet.
                apology = _failed(ctx, value)
                text = stripper.finish() + ("" if spoken else apology)
            yield text
            return
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def _completed_turn(chat_req: ChatRequest, ctx) -> str:
    try:
        outcome = await asyncio.wait_for(answer(chat_req, ctx), settings.voice_turn_deadline_s)
    except asyncio.TimeoutError:
        _timed_out(ctx)
        return SPOKEN_SLOW
    except Exception as e:
        return _failed(ctx, e)
    trace_service.record(ctx, outcome)
    return strip_voice_markdown(outcome.response.response)


def _chat_request(messages: list) -> ChatRequest | None:
    turns = [m for m in messages if isinstance(m, dict) and m.get("role") in ("user", "assistant") and "content" in m]
    last = next((i for i in range(len(turns) - 1, -1, -1) if turns[i]["role"] == "user"), None)
    if last is None or not isinstance(turns[last]["content"], str) or not turns[last]["content"].strip():
        return None
    history = []
    for m in turns[:last]:
        limit = MAX_QUESTION_CHARS if m["role"] == "user" else MAX_ANSWER_CHARS
        if isinstance(m["content"], str) and m["content"].strip():
            history.append(Message(role=m["role"], content=m["content"][:limit]))
    return ChatRequest(message=turns[last]["content"][:MAX_QUESTION_CHARS], history=history[-20:], channel="voice")


@router.post("/chat/completions")
async def vapi_chat_completions(request: Request):
    if not vapi_authenticated(request):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    try:
        req = json.loads(await request.body())
    except ValueError:
        req = None
    if not isinstance(req, dict):
        return _reply(SPOKEN_GREETING, False)
    stream = bool(req.get("stream", False))
    messages = req.get("messages")
    if not isinstance(messages, list) or not messages:
        return _reply(SPOKEN_GREETING, stream)

    try:
        chat_req = _chat_request(messages)
    except ValidationError:
        chat_req = None
    if chat_req is None:
        return _reply(SPOKEN_REPEAT, stream)

    call = req.get("call")
    call_id = call.get("id") if isinstance(call, dict) else None
    if not isinstance(call_id, str) or not call_id:
        call_id = None
    ctx = make_context(request, "voice", call_id=call_id)
    if stream:
        return _stream(_spoken_turn(chat_req, ctx))
    return _completion(await _completed_turn(chat_req, ctx))
