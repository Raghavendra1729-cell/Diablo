import asyncio
import random
import time
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from src.config import settings

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
LOCAL_SHA = "HEAD"
COMPARE_MAX_FILES = 300
# GitHub or its CDN is overloaded for a moment. All the waits of one request together stay well under a minute.
RETRY_STATUS = (500, 502, 503, 504)
SERVER_ERROR_ATTEMPTS = 5
# A dropped connection can take the whole timeout each time, so it gets fewer.
DROPPED_ATTEMPTS = 3
MAX_BACKOFF_S = 8
MAX_RETRY_AFTER_S = 10
# Shorter than the hour between worker sweeps, so each sweep sees fresh repo lists.
OWNER_REPOS_TTL_S = 300


class GitHubRateLimited(Exception):
    def __init__(self, reset_at: int):
        super().__init__(f"GitHub rate limit reached, resets at {reset_at}")
        self.reset_at = reset_at


class TreeTruncated(Exception):
    pass


@dataclass
class TreeFile:
    path: str
    size: int
    blob_sha: str


@dataclass
class FileChange:
    status: str
    path: str
    previous_path: str | None
    blob_sha: str


@dataclass
class CompareResult:
    files: list[FileChange]
    needs_full: bool


_owner_repos_cache: dict[str, tuple[float, dict[str, dict]]] = {}
_shared: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def _client() -> httpx.AsyncClient:
    """One pooled client per event loop, so a big repo does not open a TLS connection per file."""
    global _shared
    loop = asyncio.get_running_loop()
    if _shared is None or _shared[0] is not loop or _shared[1].is_closed:
        headers = {"User-Agent": "diablo-indexer", "Accept": "application/vnd.github+json"}
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
        limits = httpx.Limits(max_connections=8)
        _shared = (loop, httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(20, connect=10), limits=limits))
    return _shared[1]


async def close_client() -> None:
    global _shared
    shared, _shared = _shared, None
    if shared is not None and not shared[1].is_closed:
        try:
            await shared[1].aclose()
        except RuntimeError:
            pass  # the client belongs to an event loop that is already gone


def _check(resp: httpx.Response) -> None:
    if resp.status_code in (403, 429):
        reset = resp.headers.get("x-ratelimit-reset")
        retry_after = resp.headers.get("retry-after")
        if resp.headers.get("x-ratelimit-remaining") == "0" or retry_after:
            reset_at = int(reset) if reset else int(time.time()) + int(retry_after or 60)
            raise GitHubRateLimited(reset_at)
    resp.raise_for_status()


def _backoff(attempt: int, error: httpx.HTTPError) -> float:
    """Seconds to wait before the next attempt. Random, because the parallel downloads of one repo tend to fail
    together and should not all come back at the same moment."""
    wait = min(2**attempt, MAX_BACKOFF_S) * random.uniform(0.5, 1.5)
    if isinstance(error, httpx.HTTPStatusError):
        asked = error.response.headers.get("retry-after", "")
        if asked.isdecimal() and int(asked) <= MAX_RETRY_AFTER_S:
            wait = max(wait, int(asked))
    return wait


async def _retrying(call):
    # raw.githubusercontent.com drops some connections, or answers 503, when a big repo is fetched in parallel.
    attempt = 0
    while True:
        try:
            return await call()
        except httpx.TransportError as e:
            error, attempts = e, DROPPED_ATTEMPTS
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in RETRY_STATUS:
                raise
            error, attempts = e, SERVER_ERROR_ATTEMPTS
        attempt += 1
        if attempt >= attempts:
            raise error
        await asyncio.sleep(_backoff(attempt - 1, error))


async def _get(url: str, params: dict | None = None, follow: bool = False) -> httpx.Response:
    """Statuses that are not retried are left to the caller: a 404 means something of its own to compare()."""

    async def call() -> httpx.Response:
        resp = await _client().get(url, params=params, follow_redirects=follow)
        if resp.status_code in RETRY_STATUS:
            resp.raise_for_status()
        return resp

    return await _retrying(call)


async def _get_json(url: str, params: dict | None = None, follow: bool = False) -> dict | list:
    resp = await _get(url, params, follow)
    _check(resp)
    return resp.json()


async def commit(repo: str, ref: str) -> tuple[str, str]:
    data = await _get_json(f"{API}/repos/{repo}/commits/{quote(ref, safe='')}")
    return data["sha"], data["commit"]["committer"]["date"]


def _facts(data: dict) -> dict:
    return {
        "full_name": data.get("full_name"),
        "description": data.get("description"),
        "fork": bool(data["fork"]),
        "archived": bool(data.get("archived")),
        "private": bool(data.get("private")),
        "pushed_at": data.get("pushed_at"),
        "created_at": data.get("created_at"),
    }


async def repo_facts(repo: str) -> dict:
    """GitHub answers a renamed repo with a redirect, so the facts are those of the repo under its new name."""
    return _facts(await _get_json(f"{API}/repos/{repo}", follow=True))


async def is_public(repo: str) -> bool:
    """False when GitHub says private, or 404, which is what a token without access gets for a private or deleted repo.
    Raises on anything else (rate limit, outage), so a caller cannot take "unknown" for an answer."""
    try:
        return not (await repo_facts(repo)).get("private")
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return False
        raise


async def owner_repos(owner: str) -> dict[str, dict]:
    """Metadata of every public repo of the owner, by lowercase full name. One call, kept for five minutes."""
    cached = _owner_repos_cache.get(owner)
    if cached and time.monotonic() - cached[0] < OWNER_REPOS_TTL_S:
        return cached[1]
    data = await _get_json(f"{API}/users/{owner}/repos", {"per_page": "100", "type": "owner"})
    repos = {r["full_name"].lower(): _facts(r) for r in data}
    _owner_repos_cache[owner] = (time.monotonic(), repos)
    return repos


async def list_tree(repo: str, sha: str) -> list[TreeFile]:
    data = await _get_json(f"{API}/repos/{repo}/git/trees/{sha}", {"recursive": "1"})
    if data.get("truncated"):
        raise TreeTruncated(f"tree of {repo}@{sha} is too large for one request")
    return [TreeFile(e["path"], e.get("size", 0), e["sha"]) for e in data["tree"] if e["type"] == "blob"]


async def compare(repo: str, before: str, after: str) -> CompareResult:
    # GitHub lists at most 300 changed files, and only on the first page of the response.
    resp = await _get(f"{API}/repos/{repo}/compare/{before}...{after}")
    if resp.status_code == 404:
        return CompareResult([], needs_full=True)
    _check(resp)
    data = resp.json()
    files = data.get("files", [])
    if data.get("status") != "ahead" or len(files) >= COMPARE_MAX_FILES:
        return CompareResult([], needs_full=True)
    return CompareResult(
        [FileChange(f["status"], f["filename"], f.get("previous_filename"), f.get("sha", "")) for f in files],
        needs_full=False,
    )


async def _read_capped(url: str, max_bytes: int | None) -> bytes | None:
    async with _client().stream("GET", url) as resp:
        _check(resp)
        if max_bytes is None:
            return await resp.aread()
        try:
            declared = int(resp.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > max_bytes:
            return None
        body = bytearray()
        async for chunk in resp.aiter_bytes():
            body += chunk
            if len(body) > max_bytes:
                return None
        return bytes(body)


async def fetch_text(repo: str, sha: str, path: str, max_bytes: int | None = None) -> str | None:
    url = f"{RAW}/{repo}/{sha}/{quote(path)}"
    data = await _retrying(lambda: _read_capped(url, max_bytes))
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None
