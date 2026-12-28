"""Live view of the owner's public GitHub repositories. The owner comes from settings, and a repo name is only
used after it is found in the owner's own list."""

import asyncio
import logging
import re
from urllib.parse import quote

from src.config import settings
from src.tools import live_common as live
from src.tools.base import ToolResult

logger = logging.getLogger(__name__)

API = "https://api.github.com"
SOURCE = "GitHub API"
RECENT_COMMITS = 5
TOP_LANGUAGES = 4
# GitHub's own limit for a description, so none is cut: the model repeated the cut-off ending to a visitor.
DESCRIPTION_CHARS = 350


def profile_url() -> str:
    return f"https://github.com/{quote(settings.github_owner)}"


def _headers() -> dict[str, str]:
    headers = {"User-Agent": "diablo-live-tools", "Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


async def _get(path: str, params: dict | None = None):
    resp = await live.client().get(f"{API}{path}", params=params, headers=_headers())
    resp.raise_for_status()
    return resp.json()


def _repo(r: dict) -> dict:
    return {
        "name": r["name"],
        "description": r.get("description"),
        "language": r.get("language"),
        "stars": r.get("stargazers_count", 0),
        "pushed_at": r.get("pushed_at"),
        "url": r["html_url"],
        "fork": bool(r.get("fork")),
    }


async def _fetch_repos() -> dict:
    owner = settings.github_owner
    try:
        data = await asyncio.wait_for(
            _get(f"/users/{owner}/repos", {"per_page": "100", "type": "owner", "sort": "pushed"}), live.SITE_TIMEOUT_S
        )
        repos = sorted(
            (_repo(r) for r in data if not r.get("private")), key=lambda r: r["pushed_at"] or "", reverse=True
        )
        return {"ok": True, "repos": repos, "fetched_at": live.now_iso()}
    except Exception as e:
        logger.warning("live GitHub repo list unavailable: %s: %s", type(e).__name__, e)
        return {"ok": False, "repos": [], "error": "unavailable", "fetched_at": live.now_iso()}


async def repo_list() -> dict:
    """Every public repo of the owner, newest push first (one call covers up to 100 repos)."""
    return await live.cached("gh:repos", live.GITHUB_TTL_S, _fetch_repos, lambda v: not v["ok"])


async def summary() -> dict:
    """What /v1/live shows about GitHub; the numbers are None when GitHub cannot be read."""
    listed = await repo_list()
    if not listed["ok"]:
        return {"public_repos": None, "latest_push": None}
    own = [r for r in listed["repos"] if not r["fork"]]
    latest = own[0] if own else None
    return {
        "public_repos": len(listed["repos"]),
        "latest_push": {"repo": latest["name"], "url": latest["url"], "pushed_at": latest["pushed_at"]}
        if latest
        else None,
    }


def _unavailable(what: str, fetched_at: str) -> ToolResult:
    return ToolResult(
        success=False,
        error="unavailable",
        data={"profile_url": profile_url()},
        message=f"GitHub ({SOURCE}, fetched {live.ist_text(fetched_at)}): {what} could not be read right now. "
        f"Profile: {profile_url()}.",
    )


def _repo_line(r: dict) -> str:
    language = r["language"] or "no main language"
    stars = f"{r['stars']} stars, " if r["stars"] else ""
    pushed = (r["pushed_at"] or "")[:10] or "unknown"
    description = f" - {live.short(r['description'], DESCRIPTION_CHARS)}" if r["description"] else ""
    return f"{r['name']} ({language}, {stars}pushed {pushed}){description} {r['url']}"


async def list_my_repos(limit: int = 6) -> ToolResult:
    listed = await repo_list()
    if not listed["ok"]:
        return _unavailable("the repository list", listed["fetched_at"])
    own = [r for r in listed["repos"] if not r["fork"]][:limit]
    text = (
        f"GitHub (via {SOURCE}, fetched {live.ist_text(listed['fetched_at'])}): {len(listed['repos'])} public "
        f"repositories. Profile: {profile_url()}. Most recently pushed first:\n" + "\n".join(_repo_line(r) for r in own)
    )
    return ToolResult(
        success=True,
        data={
            "total_public": len(listed["repos"]),
            "repos": own,
            "profile_url": profile_url(),
            "fetched_at": listed["fetched_at"],
        },
        message=text,
    )


def _name_words(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", name.lower()))


def _known_repo(listed: dict, requested: str) -> dict | None:
    name = requested.strip()
    if "/" in name:
        owner, _, name = name.partition("/")
        if owner.lower() != settings.github_owner.lower():
            return None
    exact = next((r for r in listed["repos"] if r["name"].lower() == name.lower()), None)
    # "gateway" or "http server": the words a visitor uses, when they fit exactly one repo.
    words = _name_words(name)
    close = [r for r in listed["repos"] if words and f" {words} " in f" {_name_words(r['name'])} "]
    return exact or (close[0] if len(close) == 1 else None)


async def _fetch_activity(repo: dict) -> dict:
    path = f"/repos/{settings.github_owner}/{repo['name']}"
    commits, languages = await asyncio.gather(
        asyncio.wait_for(_get(f"{path}/commits", {"per_page": RECENT_COMMITS}), live.SITE_TIMEOUT_S),
        asyncio.wait_for(_get(f"{path}/languages"), live.SITE_TIMEOUT_S),
        return_exceptions=True,
    )
    if isinstance(commits, Exception) and isinstance(languages, Exception):
        logger.warning("live GitHub activity unavailable: %s: %s", type(commits).__name__, commits)
        return {"ok": False, "fetched_at": live.now_iso()}
    recent = None
    if not isinstance(commits, Exception):
        recent = [
            {
                "message": live.short(c["commit"]["message"].split("\n", 1)[0], 80),
                "date": (c["commit"].get("author") or c["commit"]["committer"])["date"],
            }
            for c in commits[:RECENT_COMMITS]
        ]
    top = None
    if not isinstance(languages, Exception):
        total = sum(languages.values()) or 1
        top = [
            {"name": n, "percent": round(100 * b / total)}
            for n, b in sorted(languages.items(), key=lambda kv: kv[1], reverse=True)[:TOP_LANGUAGES]
        ]
    return {"ok": True, "commits": recent, "languages": top, "fetched_at": live.now_iso()}


async def get_repo_activity(repo: str) -> ToolResult:
    listed = await repo_list()
    if not listed["ok"]:
        return _unavailable("the repository list", listed["fetched_at"])
    known = _known_repo(listed, repo)
    if known is None:
        return ToolResult(
            success=True,
            data=None,
            message=f"That is not one of his public repositories. His GitHub profile: {profile_url()}.",
        )
    activity = await live.cached(
        f"gh:activity:{known['name'].lower()}",
        live.GITHUB_TTL_S,
        lambda: _fetch_activity(known),
        lambda v: not v["ok"],
    )
    if not activity["ok"]:
        return _unavailable(f"the activity of {known['name']}", activity["fetched_at"])
    head = (
        f"GitHub (via {SOURCE}, fetched {live.ist_text(activity['fetched_at'])}): {known['name']}, "
        f"{known['stars']} stars, last pushed {(known['pushed_at'] or 'unknown')[:10]}, {known['url']}. "
        f"Profile: {profile_url()}."
    )
    parts = [head]
    if known["description"]:
        parts.append(f"Description: {live.short(known['description'], DESCRIPTION_CHARS)}.")
    if activity["languages"]:
        parts.append("Languages: " + ", ".join(f"{x['name']} {x['percent']}%" for x in activity["languages"]) + ".")
    if activity["commits"]:
        parts.append(
            "Latest commits: " + "; ".join(f"{c['message']} ({c['date'][:10]})" for c in activity["commits"]) + "."
        )
    return ToolResult(
        success=True,
        data={
            "repo": known,
            "commits": activity["commits"],
            "languages": activity["languages"],
            "profile_url": profile_url(),
            "fetched_at": activity["fetched_at"],
        },
        message=" ".join(parts),
    )
