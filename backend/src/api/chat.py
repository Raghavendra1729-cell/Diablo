from fastapi import APIRouter, Request

from src.api.deps import make_context
from src.api.sse import Send, event_stream
from src.retrieval.retriever import known_repo_count
from src.schemas import ChatRequest
from src.services import trace_service
from src.services.chat_service import ChatOutcome, answer

router = APIRouter()

PING_S = 10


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


@router.post("/v1/chat/stream")
async def chat_stream(body: ChatRequest, request: Request):
    body = body.model_copy(update={"channel": "web"})
    ctx = make_context(request, "web")

    async def work(send: Send):
        writing_sent = False

        async def on_token(text: str):
            await send("token", {"text": text})

        async def on_stage(stage: str):
            nonlocal writing_sent
            writing_sent = True
            await send("status", {"stage": stage})

        outcome = await answer(body, ctx, on_token, on_stage)
        trace_service.record(ctx, outcome)
        if not writing_sent:
            await send("status", {"stage": "writing"})
        await send("sources", outcome.sources)
        await send("done", _done_payload(outcome))

    return event_stream(request, ctx, "retrieving", work, trace_service.record_error, PING_S)
