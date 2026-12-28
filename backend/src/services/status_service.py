import asyncio
import json
import logging
import time
from pathlib import Path

import httpx

from src.config import BASE_DIR, settings
from src.db import stats
from src.db.pool import get_pool
from src.indexing.worker import RETENTION_DAYS
from src.vectordb import vector_store

logger = logging.getLogger(__name__)

EVAL_RESULT = BASE_DIR / "eval" / "results" / "latest.json"
ANSWER_RESULT = BASE_DIR / "eval" / "results" / "cases_holdout.json"
MATCH_RESULT = BASE_DIR / "eval" / "results" / "match.json"
GATEWAY_CACHE_S = 15
# The VM has two cores and the page polls: one build of the status per 30 s, however many visitors ask.
STATUS_CACHE_S = 30
_gateway_cache: tuple[float, dict] | None = None
_status_cache: tuple[float, dict] | None = None
_status_building: asyncio.Task | None = None


async def index_status() -> dict:
    body = {"repos": [], "jobs": {"queued": None, "running": None, "failed": None}, "chunks": None}
    try:
        async with get_pool().connection() as conn:
            repos = await stats.repo_rows(conn)
            counts = await stats.job_counts(conn)
        body["repos"] = [{**r, "indexed_at": r["indexed_at"].isoformat() if r["indexed_at"] else None} for r in repos]
        body["jobs"] = {k: counts.get(k, 0) for k in ("queued", "running", "failed")}
    except Exception as e:
        logger.warning("index status: database unavailable: %s", e)
    try:
        body["chunks"] = await asyncio.to_thread(vector_store.count)
    except Exception as e:
        logger.warning("index status: qdrant unavailable: %s", e)
    return body


def _int(value) -> int | None:
    return None if value is None else round(value)


def _eval_result() -> dict | None:
    try:
        data = json.loads(EVAL_RESULT.read_text())
        keys = (
            "git_sha",
            "git_dirty",
            "run_at",
            "k",
            "holdout_n",
            "holdout_hit_rate",
            "holdout_mrr",
            "code_read_n",
            "code_read_hit_rate",
        )
        return {k: data[k] for k in keys}
    except (OSError, ValueError, KeyError):
        return None


def _live_run(path: Path) -> dict | None:
    """How many cases of a run on the live site were right, in all and by group, with its date and its version."""
    try:
        data = json.loads(path.read_text())
        counts = {name: {"right": group["hits"], "n": group["n"]} for name, group in data["passed"].items()}
        # Misses of the answer test whose answer was right: they only ran a live lookup that was not needed.
        lookup_only = sum(not c["passed"] and all(c["checks"].values()) for c in data.get("cases", []))
        run = {k: data[k] for k in ("run_at", "server_version")}
        return {**counts.pop("all"), "groups": counts, "lookup_only": lookup_only, **run}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _provider_list(body) -> list[dict] | None:
    items = body.get("providers") if isinstance(body, dict) else None
    if not isinstance(items, list):
        return None
    out = []
    for p in items:
        if not (
            isinstance(p, dict)
            and isinstance(p.get("name"), str)
            and isinstance(p.get("healthy"), bool)
            and isinstance(p.get("last_seen"), (str, type(None)))
        ):
            return None
        out.append({"name": p["name"], "healthy": p["healthy"], "last_seen": p["last_seen"]})
    return out


async def _gateway_state() -> dict:
    global _gateway_cache
    now = time.monotonic()
    if _gateway_cache and now - _gateway_cache[0] < GATEWAY_CACHE_S:
        return _gateway_cache[1]
    if not settings.gateway_url:
        return {"state": "off", "providers": None}
    url = settings.gateway_url.removesuffix("/").removesuffix("/v1") + "/v1/status"
    result = {"state": "unknown", "providers": None}
    try:
        async with httpx.AsyncClient(timeout=1) as client:
            resp = await client.get(url)
        if resp.status_code >= 500:
            result["state"] = "down"
        elif resp.status_code == 200:
            providers = _provider_list(resp.json())
            if providers is not None:
                result = {"state": "up", "providers": providers}
    except httpx.HTTPError:
        result["state"] = "down"
    except Exception as e:
        logger.warning("could not read the gateway status reply: %s", e)
    _gateway_cache = (now, result)
    return result


async def _refresh_status() -> dict:
    global _status_cache
    body = await _build_status()
    _status_cache = (time.monotonic(), body)
    return body


async def status() -> dict:
    """Requests that arrive while the status is being built wait for that build instead of starting their own."""
    global _status_building
    if _status_cache and time.monotonic() - _status_cache[0] < STATUS_CACHE_S:
        return _status_cache[1]
    if _status_building is None or _status_building.done():
        _status_building = asyncio.ensure_future(_refresh_status())
    return await asyncio.shield(_status_building)


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


async def _indexed_repo_count() -> int | None:
    try:
        return len(await asyncio.to_thread(vector_store.repo_names))
    except Exception as e:
        logger.warning("status: qdrant unavailable: %s", e)
        return None


async def _build_status() -> dict:
    index = {"repos": await _indexed_repo_count(), "last_indexed_at": None}
    index["push_to_searchable_s"] = {"p50": None, "p95": None, "n": 0}
    latency = {"first_token": {"p50": None, "p95": None}, "total": {"p50": None, "p95": None}, "n": 0}
    fallbacks = None
    errors = None
    usage = {"answers_24h": None, "answers_7d": None, "answers_total": None}
    tools = {"calls_7d": None, "ok_7d": None, "success_rate_7d": None, "by_tool": []}
    history = {"kept_days": RETENTION_DAYS, "answers_by_day": None, "answers_by_second": None}
    webhooks = {"enabled": bool(settings.github_webhook_secret), "last_received_at": None, "received_7d": None}
    try:
        async with get_pool().connection() as conn:
            last = await stats.last_indexed_at(conn)
            push = await stats.push_to_searchable(conn)
            lat = await stats.chat_latency(conn)
            errors = await stats.errors_24h(conn)
            counts = await stats.answer_counts(conn)
            by_tool = await stats.tool_calls_7d(conn)
            hooks = await stats.webhook_activity(conn)
            by_day = await stats.answers_by_day(conn)
            by_second = await stats.answers_by_second(conn)
        index["last_indexed_at"] = last.isoformat() if last else None
        index["push_to_searchable_s"] = {"p50": _rounded(push["p50"]), "p95": _rounded(push["p95"]), "n": push["n"]}
        latency = {
            "first_token": {"p50": _int(lat["ft50"]), "p95": _int(lat["ft95"])},
            "total": {"p50": _int(lat["t50"]), "p95": _int(lat["t95"])},
            "n": lat["n"],
        }
        fallbacks = lat["fallbacks"]
        webhooks["last_received_at"] = hooks["last"].isoformat() if hooks["last"] else None
        webhooks["received_7d"] = hooks["d7"]
        usage = {"answers_24h": counts["d1"], "answers_7d": counts["d7"], "answers_total": counts["total"]}
        history["answers_by_day"] = [{"day": d["day"].isoformat(), "answers": d["answers"]} for d in by_day]
        history["answers_by_second"] = by_second
        calls, ok = sum(t["calls"] for t in by_tool), sum(t["ok"] for t in by_tool)
        tools = {
            "calls_7d": calls,
            "ok_7d": ok,
            "success_rate_7d": round(ok / calls, 3) if calls else None,
            "by_tool": [{"name": t["name"], "calls": t["calls"], "ok": t["ok"]} for t in by_tool],
        }
    except Exception as e:
        logger.warning("status: database unavailable: %s", e)
    features = {"booking": settings.booking_enabled, "voice": bool(settings.vapi_secret)}
    if settings.voice_number:
        features["voice_number"] = settings.voice_number
    if settings.live_metrics_url:
        features["live_metrics_url"] = settings.live_metrics_url
    return {
        "version": settings.git_sha,
        "index": index,
        "eval": _eval_result(),
        "answer_eval": _live_run(ANSWER_RESULT),
        "match_eval": _live_run(MATCH_RESULT),
        "latency_ms": latency,
        "providers": {
            "gateway": {"url_configured": bool(settings.gateway_url), **await _gateway_state()},
            "fallbacks_24h": fallbacks,
            "errors_24h": errors,
        },
        "features": features,
        "usage": usage,
        "history": history,
        "tools": tools,
        "webhooks": webhooks,
    }
