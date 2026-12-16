"""Live competitive programming profiles of the owner, from each site's public data. No keys, and the handles
come from settings, so a visitor can only choose which site to look at."""

import asyncio
import logging
import re
import time
from typing import Awaitable, Callable
from urllib.parse import quote

from src.config import settings
from src.tools import live_common as live
from src.tools.base import ToolResult

logger = logging.getLogger(__name__)

SITES = ("codeforces", "leetcode", "atcoder", "codechef")
LABELS = {"codeforces": "Codeforces", "leetcode": "LeetCode", "atcoder": "AtCoder", "codechef": "CodeChef"}
SOURCES = {
    "codeforces": "Codeforces official API",
    "leetcode": "LeetCode GraphQL",
    "atcoder": "AtCoder history and kenkoooo API",
    "codechef": "CodeChef profile page",
}
ALIASES = {"cf": "codeforces", "lc": "leetcode", "ac": "atcoder", "cc": "codechef"}
RECENT = 5
LEETCODE_START_RATING = 1500
HISTORY_RECENT = 4
AGENT = "diablo-portfolio-bot (reads one public profile, cached for minutes)"
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
ATCODER_COLORS = ((400, "gray"), (800, "brown"), (1200, "green"), (1600, "cyan"), (2000, "blue"), (2400, "yellow"))


def normalize_site(site: str) -> str:
    """One site, or "all" for anything that is not a site."""
    name = site.strip().lower()
    name = ALIASES.get(name, name)
    return name if name in SITES else "all"


def _handle(site: str) -> str:
    return getattr(settings, f"{site}_handle")


def _profile_url(site: str) -> str:
    handle = quote(_handle(site))
    return {
        "codeforces": f"https://codeforces.com/profile/{handle}",
        "leetcode": f"https://leetcode.com/u/{handle}/",
        "atcoder": f"https://atcoder.jp/users/{handle}",
        "codechef": f"https://www.codechef.com/users/{handle}",
    }[site]


async def _get(url: str, params: dict | None = None, headers: dict | None = None):
    resp = await live.client().get(url, params=params, headers=headers or {"User-Agent": AGENT})
    resp.raise_for_status()
    return resp


VERDICTS = {
    "OK": "Accepted",
    "AC": "Accepted",
    "WA": "Wrong answer",
    "TLE": "Time limit exceeded",
    "MLE": "Memory limit exceeded",
    "RE": "Runtime error",
    "CE": "Compile error",
}


def _verdict(raw: str) -> str:
    """Codeforces says WRONG_ANSWER, AtCoder says WA; anything else it does not know is kept as it came."""
    if raw in VERDICTS:
        return VERDICTS[raw]
    return raw.replace("_", " ").capitalize() if "_" in raw or len(raw) > 4 else raw


def _recent(problem: str, verdict: str, lang: str | None, epoch) -> dict:
    return {"problem": problem, "verdict": verdict, "lang": lang, "at": live.iso_from_epoch(epoch)}


def _history(events: list[tuple[str, int, int]]) -> dict | None:
    """The rating story from rated contests as (date, old rating, new rating), oldest first: the first contest,
    the last few changes and the change since the first one. None when there is no rated contest."""
    if not events:
        return None
    first = events[0]
    return {
        "first": {"at": first[0], "rating": first[2]},
        "recent": [{"at": at, "old": old, "new": new} for at, old, new in events[-HISTORY_RECENT:]],
        "change": events[-1][2] - first[2],
        "count": len(events),
    }


async def _codeforces(handle: str) -> dict:
    api = "https://codeforces.com/api"
    info, rating, status = await asyncio.gather(
        _get(f"{api}/user.info", {"handles": handle}),
        _get(f"{api}/user.rating", {"handle": handle}),
        _get(f"{api}/user.status", {"handle": handle, "from": 1, "count": 10}),
        return_exceptions=True,
    )
    if isinstance(info, Exception):
        raise info
    user = info.json()["result"][0]
    recent = []
    if not isinstance(status, Exception):
        for s in status.json().get("result", [])[:RECENT]:
            p = s["problem"]
            name = f"{p.get('contestId', '')}{p.get('index', '')} {p['name']}".strip()
            recent.append(
                _recent(
                    name, _verdict(s.get("verdict", "TESTING")), s.get("programmingLanguage"), s["creationTimeSeconds"]
                )
            )
    rated = [] if isinstance(rating, Exception) else rating.json().get("result", [])
    events = [
        (live.iso_from_epoch(c["ratingUpdateTimeSeconds"])[:10], c["oldRating"], c["newRating"])
        for c in rated
        if {"ratingUpdateTimeSeconds", "oldRating", "newRating"} <= c.keys()
    ]
    contests = None if isinstance(rating, Exception) else len(rated)
    return {
        "rating": user.get("rating"),
        "max_rating": user.get("maxRating"),
        "rank": user.get("rank"),
        "solved": None,
        "contests": contests,
        "recent": recent,
        "history": _history(events),
    }


_LEETCODE_QUERY = """query live($u: String!) {
  matchedUser(username: $u) { submitStatsGlobal { acSubmissionNum { difficulty count } } profile { ranking } }
  userContestRanking(username: $u) { rating attendedContestsCount topPercentage globalRanking }
  userContestRankingHistory(username: $u) { attended rating contest { startTime } }
  recentAcSubmissionList(username: $u, limit: 5) { title titleSlug timestamp lang }
}"""


async def _leetcode(handle: str) -> dict:
    resp = await live.client().post(
        "https://leetcode.com/graphql",
        json={"query": _LEETCODE_QUERY, "variables": {"u": handle}},
        headers={"User-Agent": BROWSER, "Referer": "https://leetcode.com", "Content-Type": "application/json"},
    )
    resp.raise_for_status()
    data = resp.json()["data"]
    user = data["matchedUser"]
    if user is None:
        raise ValueError("no such LeetCode user")
    counts = {c["difficulty"]: c["count"] for c in user["submitStatsGlobal"]["acSubmissionNum"]}
    contest = data.get("userContestRanking") or {}
    top = contest.get("topPercentage")
    events, before = [], LEETCODE_START_RATING
    for c in data.get("userContestRankingHistory") or []:
        if c.get("attended") and c.get("rating") is not None and (c.get("contest") or {}).get("startTime"):
            events.append((live.iso_from_epoch(c["contest"]["startTime"])[:10], round(before), round(c["rating"])))
            before = c["rating"]
    return {
        "rating": round(contest["rating"]) if contest.get("rating") is not None else None,
        "max_rating": None,
        "rank": f"Top {top:.1f}%" if top is not None else None,
        "solved": counts.get("All"),
        "contests": contest.get("attendedContestsCount"),
        "recent": [
            _recent(s["title"], "Accepted", s.get("lang"), s["timestamp"])
            for s in (data.get("recentAcSubmissionList") or [])[:RECENT]
        ],
        "history": _history(events),
    }


def _atcoder_color(rating: int | None) -> str | None:
    if rating is None:
        return None
    return next((name for limit, name in ATCODER_COLORS if rating < limit), "orange" if rating < 2800 else "red")


async def _atcoder(handle: str) -> dict:
    user = quote(handle)
    since = int(time.time()) - 90 * 86400
    history, subs, ac_rank = await asyncio.gather(
        _get(f"https://atcoder.jp/users/{user}/history/json"),
        _get(
            "https://kenkoooo.com/atcoder/atcoder-api/v3/user/submissions",
            {"user": handle, "from_second": since},
        ),
        _get("https://kenkoooo.com/atcoder/atcoder-api/v3/user/ac_rank", {"user": handle}),
        return_exceptions=True,
    )
    if isinstance(history, Exception):
        raise history
    entries = [e for e in history.json() if "NewRating" in e]
    ratings = [e["NewRating"] for e in entries]
    events = [
        (str(e.get("EndTime", ""))[:10], e["OldRating"], e["NewRating"])
        for e in entries
        if e.get("IsRated", True) and "OldRating" in e and e.get("EndTime")
    ]
    rating = ratings[-1] if ratings else None
    recent = []
    if not isinstance(subs, Exception):
        newest = sorted(subs.json(), key=lambda s: s["epoch_second"], reverse=True)[:RECENT]
        recent = [_recent(s["problem_id"], _verdict(s["result"]), s.get("language"), s["epoch_second"]) for s in newest]
    return {
        "rating": rating,
        "max_rating": max(ratings) if ratings else None,
        "rank": _atcoder_color(rating),
        "solved": None if isinstance(ac_rank, Exception) else ac_rank.json().get("count"),
        "contests": len(ratings),
        "recent": recent,
        "history": _history(events),
    }


_CC_RATING = re.compile(r"rating-number[^>]*>\s*(\d{3,4})")
_CC_STAR_BLOCK = re.compile(r'class="rating-star"(.*?)</div>', re.DOTALL)
_CC_STAR = re.compile(r"&#9733;|&starf;|★")
_CC_HIGHEST = re.compile(r"Highest Rating\s*(?:<[^>]*>\s*)*(\d{3,4})", re.IGNORECASE)


async def _codechef(handle: str) -> dict:
    page = (await _get(f"https://www.codechef.com/users/{quote(handle)}", headers={"User-Agent": AGENT})).text
    rating = _CC_RATING.search(page)
    if rating is None:
        raise ValueError("rating not found on the CodeChef page")
    block = _CC_STAR_BLOCK.search(page)
    stars = len(_CC_STAR.findall(block.group(1))) if block else 0
    highest = _CC_HIGHEST.search(page)
    return {
        "rating": int(rating.group(1)),
        "max_rating": int(highest.group(1)) if highest else None,
        "rank": f"{stars} star" if stars else None,
        "solved": None,
        "contests": None,
        "recent": [],
        "history": None,
    }


_FETCHERS: dict[str, Callable[[str], Awaitable[dict]]] = {
    "codeforces": _codeforces,
    "leetcode": _leetcode,
    "atcoder": _atcoder,
    "codechef": _codechef,
}


async def _fetch_site(site: str) -> dict:
    """Never raises: a site that cannot be read is {"ok": False, "error": "unavailable"}."""
    row = {
        "site": site,
        "label": LABELS[site],
        "handle": _handle(site),
        "url": _profile_url(site),
        "source": SOURCES[site],
        "ok": False,
        "rating": None,
        "max_rating": None,
        "rank": None,
        "solved": None,
        "contests": None,
        "recent": [],
        "history": None,
    }
    try:
        data = await asyncio.wait_for(_FETCHERS[site](_handle(site)), live.SITE_TIMEOUT_S)
        row = {**row, **data, "ok": True}
    except Exception as e:
        logger.warning("live %s profile unavailable: %s: %s", site, type(e).__name__, e)
        row["error"] = "unavailable"
    return {**row, "fetched_at": live.now_iso()}


async def site_profile(site: str) -> dict:
    return await live.cached(f"cp:{site}", live.CP_TTL_S, lambda: _fetch_site(site), lambda r: not r["ok"])


async def profiles(site: str = "all") -> list[dict]:
    site = normalize_site(site)
    return list(await asyncio.gather(*(site_profile(s) for s in (SITES if site == "all" else (site,)))))


def _history_text(h: dict) -> str:
    text = f" History: first rated contest {h['first']['at']} at {h['first']['rating']}"
    if h["count"] > 1:
        steps = ", ".join(f"{r['at']} {r['old']}->{r['new']}" for r in h["recent"])
        text += f"; last {len(h['recent'])} changes {steps}; {h['change']:+d} since the first contest"
    return text + "."


def _line(p: dict) -> str:
    head = f"{p['label']} (via {p['source']}, fetched {live.ist_text(p['fetched_at'])})"
    link = f" Profile: {p['url']}."
    if not p["ok"]:
        return f"{head}: could not be read right now.{link}"
    facts = []
    if p["rating"] is not None:
        facts.append(f"rating {p['rating']}")
    if p["max_rating"] is not None:
        facts.append(f"max {p['max_rating']}")
    if p["rank"]:
        facts.append(f"rank {p['rank']}")
    if p["solved"] is not None:
        facts.append(f"{p['solved']} problems solved")
    if p["contests"] is not None:
        facts.append(f"{p['contests']} contests")
    text = f"{head}: {', '.join(facts) or 'no rating yet'}.{link}"
    if p.get("history"):
        text += _history_text(p["history"])
    if p["recent"]:
        items = [
            f"{live.short(r['problem'], 90)} ({r['verdict']}, {r['lang'] or 'language unknown'}, {r['at'][:10]})"
            for r in p["recent"]
        ]
        text += " Recent: " + "; ".join(items) + "."
    return text


async def get_cp_profiles(site: str = "all") -> ToolResult:
    rows = await profiles(site)
    text = "\n".join(_line(p) for p in rows)
    github = f"https://github.com/{quote(settings.github_owner)}"
    if len(rows) > 1:
        text += f"\nGitHub profile: {github}"
    ok = any(p["ok"] for p in rows)
    return ToolResult(
        success=ok,
        data={"sites": rows, "github_url": github, "fetched_at": max(p["fetched_at"] for p in rows)},
        error=None if ok else "unavailable",
        message=text,
    )
