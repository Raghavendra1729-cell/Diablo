from fastapi import APIRouter, Request

from src.api.deps import make_context
from src.api.sse import Send, event_stream
from src.retrieval.citations import sources_for
from src.retrieval.retriever import known_repo_count
from src.schemas import MatchRequest
from src.services import trace_service
from src.services.match_service import MatchOutcome, match

router = APIRouter()

PING_S = 10
NOTHING_TO_CHECK = (
    "There is nothing in this text that his files could show. "
    "Paste the text of a job post, or a list of the skills you are looking for."
)


def _done_payload(outcome: MatchOutcome) -> dict:
    return {
        "message": None if outcome.points else NOTHING_TO_CHECK,
        "points": [
            {"point": p.text, "verdict": p.verdict, "reason": p.reason, "sources": sources_for(p.proof)}
            for p in outcome.points
        ],
        "not_checked": outcome.not_checked,
        "ask": outcome.ask,
        "searched_repos": known_repo_count() if outcome.points else None,
        "latency_ms": outcome.timings,
    }


@router.post("/v1/match/stream")
async def match_stream(body: MatchRequest, request: Request):
    ctx = make_context(request, "match")

    async def work(send: Send):
        async def on_stage(stage: str):
            await send("status", {"stage": stage})

        outcome = await match(body.text, ctx, on_stage)
        trace_service.record_match(ctx, outcome)
        await send("done", _done_payload(outcome))

    return event_stream(request, ctx, "reading", work, trace_service.record_match_error, PING_S)
