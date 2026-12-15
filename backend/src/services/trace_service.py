import asyncio
import logging

from src.db import traces
from src.db.pool import get_pool
from src.llm.llm_client import CallContext
from src.services.chat_service import ChatOutcome

logger = logging.getLogger(__name__)

STAGES = ("guardrails", "retrieve", "model", "tools")
_pending: set[asyncio.Task] = set()


def _chunks(sources: list[dict]) -> list[dict]:
    keys = ("repo", "path", "sha", "start_line", "end_line", "score")
    return [{**{k: s[k] for k in keys}, "rank": i + 1} for i, s in enumerate(sources)]


async def _save(ctx: CallContext, outcome: ChatOutcome | None, error: str | None) -> None:
    t = outcome.timings if outcome else {}
    stages = [{"name": name, "ms": t[name]} for name in STAGES if name in t]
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
            )
    except Exception as e:
        logger.warning("could not save trace %s: %s", ctx.request_id, e)


def _in_background(coro) -> None:
    """A slow or missing database never delays an answer."""
    task = asyncio.get_running_loop().create_task(coro)
    _pending.add(task)
    task.add_done_callback(_pending.discard)


def record(ctx: CallContext, outcome: ChatOutcome) -> None:
    _in_background(_save(ctx, outcome, None))


def record_error(ctx: CallContext, code: str) -> None:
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
        "stages": row["stages"],
        "chunks": row["chunks"],
        "provider": row["provider"],
        "fallback": row["fallback"],
    }
