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
# Lines of a job description with one of these are things to ask him.
_ASK = re.compile(r"\d|\b(?:years?|office|remote|on site|notice|salary|visa)\b", re.IGNORECASE)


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


def _block(tag: str, text: str) -> str:
    found = re.search(rf"<{tag}>\n(.*?)\n</{tag}>", text, re.DOTALL)
    return found.group(1) if found else ""


def _key_words(text: str) -> list[str]:
    return re.findall(r"[A-Z][\w.+#-]*|\w{5,}", text)


def _job_points(job_text: str) -> str:
    """The lists in a job description: one point for each item. Without a list it is not a job description."""
    items = [line[2:].strip() for line in job_text.splitlines() if line[:2] in ("- ", "* ")]
    points = [{"point": item, "words": _key_words(item)} for item in items if not _ASK.search(item)]
    return json.dumps({"points": points[:8], "ask": [item for item in items if _ASK.search(item)][:5]})


def _verdicts(points: str) -> str:
    """A point is backed by the passages that have one of its words."""
    results = []
    for n, part in enumerate(re.split(r"^Point \d+: ", points, flags=re.MULTILINE)[1:], start=1):
        point, _, found = part.partition("\n")
        words = _key_words(point)
        passages = re.findall(r"^Passage (\d+) (.*?)(?=^Passage \d+ |\Z)", found, flags=re.MULTILINE | re.DOTALL)
        proof = [int(number) for number, text in passages if any(w.lower() in text.lower() for w in words)]
        reason = f"The passages {'name' if proof else 'do not name'} {' or '.join(words)}."
        verdict = "backed" if proof else "none"
        results.append({"point": n, "reason": reason, "passages": proof, "verdict": verdict})
    return json.dumps({"results": results})


def _reply(model: str, messages: list[dict]) -> str:
    text = _last_user_text(messages)
    if "<job_text>" in text:
        return _job_points(_block("job_text", text))
    if "<points>" in text:
        return _verdicts(_block("points", text))
    return text if model == "small" else _context_answer(text)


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
