"""What the live tools share: one HTTP client, a time-limited cache with one fetch at a time per key, and the
time format the model is given.

Caching policy: coding-site results are kept 10 minutes (ratings move a few times a month and the sites are not
mine to hammer), GitHub results 5 minutes (60 unauthenticated calls an hour, and a push should show soon), and a
failed fetch 1 minute (an outage is not retried for every visitor). Visitors who arrive while a fetch is running
share it (single flight), so a burst costs one upstream call. Each request times out after 5 seconds because the
VM is small and a slow site must not hold a chat open."""

import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

import httpx

from src.tools.calendar_tools import IST

# Coding-site ratings change a few times a month, and the sites are not ours to hammer.
CP_TTL_S = 600
# GitHub allows 60 unauthenticated calls an hour, and a push should show up within minutes.
GITHUB_TTL_S = 300
# A site that just failed is not asked again for a minute, so an outage is not hit once per visitor.
FAILED_TTL_S = 60
# The VM is small: a slow site must not hold a request for long.
REQUEST_TIMEOUT_S = 5
SITE_TIMEOUT_S = 8

_cache: dict[str, tuple[float, Any]] = {}
_fetching: dict[str, asyncio.Task] = {}
_shared: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def client() -> httpx.AsyncClient:
    """One pooled client per event loop."""
    global _shared
    loop = asyncio.get_running_loop()
    if _shared is None or _shared[0] is not loop or _shared[1].is_closed:
        _shared = (loop, httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S, follow_redirects=True))
    return _shared[1]


async def close_client() -> None:
    global _shared
    shared, _shared = _shared, None
    if shared is not None and not shared[1].is_closed:
        try:
            await shared[1].aclose()
        except RuntimeError:
            pass  # the client belongs to an event loop that is already gone


def clear_cache() -> None:
    _cache.clear()
    _fetching.clear()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def iso_from_epoch(seconds: float | str | int) -> str:
    return datetime.fromtimestamp(int(seconds), timezone.utc).isoformat(timespec="seconds")


def ist_text(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(IST).strftime("%Y-%m-%d %H:%M IST")


def short(text: str | None, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


async def cached(key: str, ttl_s: float, fetch: Callable[[], Awaitable[Any]], failed=lambda v: False) -> Any:
    """The value for key, fetched at most once per ttl_s. Visitors who arrive while a fetch is running wait for
    it instead of starting their own. fetch must not raise; a value that failed(value) calls failed is kept for
    FAILED_TTL_S only."""
    hit = _cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    task = _fetching.get(key)
    if task is None or task.done():
        task = _fetching[key] = asyncio.ensure_future(_store(key, ttl_s, fetch, failed))
    return await asyncio.shield(task)


async def _store(key: str, ttl_s: float, fetch: Callable[[], Awaitable[Any]], failed) -> Any:
    try:
        value = await fetch()
        if len(_cache) > 256:
            _cache.clear()
        _cache[key] = (time.monotonic() + (FAILED_TTL_S if failed(value) else ttl_s), value)
        return value
    finally:
        _fetching.pop(key, None)
