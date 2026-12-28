import asyncio

from src.tools import cp_tools, github_tools
from src.tools import live_common as live

CP_FIELDS = ("site", "label", "handle", "url", "ok", "rating", "max_rating", "rank", "solved", "contests", "recent")


async def live_view() -> dict:
    """The public /v1/live body. It goes through the caches of the tools, so a burst of visitors costs the sites one
    request each per cache lifetime."""
    sites, github = await asyncio.gather(cp_tools.profiles("all"), github_tools.summary())
    return {
        "fetched_at": max([p["fetched_at"] for p in sites], default=live.now_iso()),
        "cp": [{**{k: p[k] for k in CP_FIELDS}, "fetched_at": p["fetched_at"]} for p in sites],
        "github": github,
    }
