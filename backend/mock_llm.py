"""Fake OpenAI-compatible model for local runs without a key.

uvicorn mock_llm:app --port 8300
"""

import json
import re
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI(title="Mock model")

NO_INFO = "I do not have that information in my data."


def _last_user_text(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            return m.get("content") or ""
    return ""


def _context_answer(question: str) -> str:
    match = re.search(r"<context>(.*?)</context>", question, re.DOTALL)
    context = match.group(1).strip() if match else ""
    if not context or context.lower().startswith(("no relevant context", "[no relevant context")):
        return NO_INFO
    first_chunk = context.split("\n\n---\n\n")[0]
    lines = first_chunk.splitlines()
    if lines and lines[0].startswith("["):
        lines = lines[1:]
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(lines).strip())
    return " ".join(sentences[:2])


def _reply(model: str, messages: list[dict]) -> str:
    if model == "small":
        return _last_user_text(messages)
    return _context_answer(_last_user_text(messages))


def _words(text: str) -> list[str]:
    return re.findall(r"\S+\s*", text)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/v1/status")
async def provider_status():
    return {"providers": [{"name": "mock", "healthy": True, "last_seen": None}]}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    model = body.get("model", "")
    text = _reply(model, body.get("messages", []))
    chunk_id, created = "chatcmpl-mock", int(time.time())

    if not body.get("stream"):
        return JSONResponse(
            {
                "id": chunk_id,
                "object": "chat.completion",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            }
        )

    def chunk(delta: dict, finish: str | None = None) -> str:
        data = {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        return f"data: {json.dumps(data)}\n\n"

    async def events():
        yield chunk({"role": "assistant", "content": ""})
        for word in _words(text):
            yield chunk({"content": word})
        yield chunk({}, "stop")
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
