import asyncio
import logging

from prometheus_client import Counter, Histogram

from src.db import traces
from src.db.pool import get_pool
from src.llm.llm_client import CallContext
from src.services.chat_service import ChatOutcome

logger = logging.getLogger(__name__)

STAGES = ("guardrails", "retrieve", "model", "tools")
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


def _chunks(sources: list[dict]) -> list[dict]:
    keys = ("repo", "path", "sha", "start_line", "end_line", "score")
    return [{**{k: s[k] for k in keys}, "rank": i + 1} for i, s in enumerate(sources)]


async def _save(ctx: CallContext, outcome: ChatOutcome | None, error: str | None) -> None:
    t = outcome.timings if outcome else {}
    stages = [{"name": name, "ms": t[name]} for name in STAGES if name in t]
    stages += [{"name": name, "ms": t[name], "part_of": stage} for name, stage in PARTS.items() if name in t]
    try:
        async with get_pool().connection() as conn:
            await traces.save(
                conn,
                ctx.request_id,
                ctx.channel,
                stages,
                _chunks(outcome.sources) if outcome else [],
                ctx.provider,
                ctx.fallback,
                t.get("first_token"),
                t.get("total"),
                error,
                outcome.tools if outcome else [],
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
    _in_background(_save(ctx, outcome, None))


def record_error(ctx: CallContext, code: str) -> None:
    CHAT_REQUESTS.labels(code, "none").inc()
    _in_background(_save(ctx, None, code))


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
        "chunks": row["chunks"],
        "provider": row["provider"],
        "fallback": row["fallback"],
        "tools": row["tools"],
    }
