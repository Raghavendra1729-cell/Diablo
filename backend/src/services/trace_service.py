import asyncio
import logging

from prometheus_client import Counter, Histogram

from src.db import traces
from src.db.pool import get_pool
from src.llm.llm_client import CallContext
from src.retrieval.citations import sources_for
from src.retrieval.retriever import RetrievedChunk
from src.services.chat_service import ChatOutcome
from src.services.match_service import MatchOutcome

logger = logging.getLogger(__name__)

STAGES = ("guardrails", "read", "retrieve", "model", "check", "tools")
# What a stage spent its time on, by the stage it belongs to.
PARTS = {"search": "retrieve", "read_code": "retrieve", "model_wait": "model", "thinking": "model"}
CHAT_REQUESTS = Counter("diablo_chat_requests", "Chat requests by outcome and reply kind", ["outcome", "kind"])
FIRST_TOKEN = Histogram(
    "diablo_first_token_seconds", "Seconds from the request to the first token", buckets=(0.25, 0.5, 1, 2, 4, 8, 15, 30)
)
ANSWER_TIME = Histogram(
    "diablo_answer_seconds", "Seconds from the request to the finished answer", buckets=(0.5, 1, 2, 4, 8, 15, 30, 60)
)
RETRIEVAL = Histogram(
    "diablo_retrieval_seconds", "Seconds spent retrieving context", buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5)
)
_pending: set[asyncio.Task] = set()


def _chunks(given: list[RetrievedChunk], sources: list[dict]) -> list[dict]:
    """Every chunk the model was given, in that order. `used` marks the ones the page links to."""
    keys = ("repo", "path", "sha", "start_line", "end_line", "score", "kind")
    return [
        {**{k: c[k] for k in keys}, "rank": i, "used": c in sources} for i, c in enumerate(sources_for(given), start=1)
    ]


async def _save(ctx: CallContext, t: dict[str, int], chunks: list[dict], tools: list[dict], error: str | None) -> None:
    stages = [{"name": name, "ms": t[name]} for name in STAGES if name in t]
    stages += [{"name": name, "ms": t[name], "part_of": stage} for name, stage in PARTS.items() if name in t]
    try:
        async with get_pool().connection() as conn:
            await traces.save(
                conn,
                ctx.request_id,
                ctx.channel,
                stages,
                chunks,
                ctx.provider,
                ctx.fallback,
                t.get("first_token"),
                t.get("total"),
                error,
                tools,
            )
    except Exception as e:
        logger.warning("could not save trace %s: %s", ctx.request_id, e)


def _in_background(coro) -> None:
    """A slow or missing database never delays an answer."""
    task = asyncio.get_running_loop().create_task(coro)
    _pending.add(task)
    task.add_done_callback(_pending.discard)


def record(ctx: CallContext, outcome: ChatOutcome) -> None:
    CHAT_REQUESTS.labels("ok", outcome.kind).inc()
    for histogram, stage in ((FIRST_TOKEN, "first_token"), (ANSWER_TIME, "total"), (RETRIEVAL, "retrieve")):
        if outcome.timings.get(stage) is not None:
            histogram.observe(outcome.timings[stage] / 1000)
    _in_background(_save(ctx, outcome.timings, _chunks(outcome.context, outcome.sources), outcome.tools, None))


def record_error(ctx: CallContext, code: str) -> None:
    CHAT_REQUESTS.labels(code, "none").inc()
    _in_background(_save(ctx, {}, [], [], code))


def record_match(ctx: CallContext, outcome: MatchOutcome) -> None:
    """A trace only: the counters and histograms above are about chat answers."""
    given = [chunk for point in outcome.points for chunk in point.passages.values()]
    cited = sources_for([chunk for point in outcome.points for chunk in point.proof])
    _in_background(_save(ctx, outcome.timings, _chunks(given, cited), [], None))


def record_match_error(ctx: CallContext, code: str) -> None:
    _in_background(_save(ctx, {}, [], [], code))


async def get_trace(request_id: str) -> dict | None:
    async with get_pool().connection() as conn:
        row = await traces.get(conn, request_id)
    if row is None:
        return None
    return {
        "request_id": row["request_id"],
        "channel": row["channel"],
        "created_at": row["created_at"].isoformat(),
        "stages": [s for s in row["stages"] if "part_of" not in s],
        "parts": [s for s in row["stages"] if "part_of" in s],
        "first_token_ms": row["first_token_ms"],
        "total_ms": row["total_ms"],
        "chunks": row["chunks"],
        "provider": row["provider"],
        "fallback": row["fallback"],
        "tools": row["tools"],
    }
