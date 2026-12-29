"""The background worker. Its policy, in plain words:

- It takes one index job at a time from the queue. Jobs queued for the same repo are merged into one.
- Once an hour (REPO_DISCOVERY_EVERY_S) it polls GitHub for new public repos created after DISCOVER_REPOS_SINCE
  and adds them, because a personal account sends no event when a repo is created. In the same pass it queues a
  catch-up job for any indexed repo that was pushed to after it was last indexed, which covers a missed webhook,
  and removes a repo that was deleted or made private. Every job checks that too before it reads a file.
- Nothing re-indexes everything on a timer. A repo is indexed in full only when it is new, when its rules change,
  or when I ask by hand (POST /admin/reindex). A push only indexes the files that changed.
- repos.yaml is the list of repos and their rules. On the server it is read once at every start, so a deploy brings
  a new repo or a changed rule into the index.
- Webhooks are not registered here: the server token has no hook scope, so scripts/register_webhooks.py does it
  from my machine.
"""

import asyncio
import logging
import time
from datetime import datetime, timezone

import httpx
import yaml
from prometheus_client import Counter, Histogram
from psycopg_pool import AsyncConnectionPool

from src.config import REPOS_YAML, settings
from src.db import events, jobs, repos, traces
from src.db.migrate import run_migrations
from src.indexing import github
from src.indexing.indexer import IndexResult, apply_changes, index_repo_full
from src.retrieval import code_reader, retriever
from src.vectordb import vector_store

logger = logging.getLogger(__name__)

JOBS = Counter("diablo_index_jobs", "Index jobs that ended", ["status"])
PUSH_TO_SEARCHABLE = Histogram(
    "diablo_push_to_searchable_seconds",
    "Seconds from a push job being queued to it being searchable",
    buckets=(5, 10, 30, 60, 120, 300, 600, 1800),
)

BACKOFF_BASE_S = 30
STUCK_AFTER_MIN = 15
STUCK_CHECK_EVERY_S = 300
CLEANUP_EVERY_S = 86400
RETENTION_DAYS = 30


class NotPublic(Exception):
    """The repo of a job was deleted or made private."""


async def _run(job: dict, repo: dict) -> tuple[str, IndexResult]:
    """Indexes the head of the default branch as GitHub reports it now, whatever the job was queued for."""
    name = repo["full_name"]
    # Every way in (push, sweep, discovery, admin) ends in a job, so this is where a private repo is stopped.
    if not await github.is_public(name):
        raise NotPublic(name)
    head = (await github.commit(name, "HEAD"))[0]
    rules = (repo["include_paths"], repo["third_party_paths"], repo["own_work"])
    await asyncio.to_thread(_ensure_collection)
    # A failed attempt may have written files that upstream has since reverted, so a retry never trusts the old base.
    base = None if job["kind"] == "full" or job["attempts"] > 1 else repo["indexed_sha"]
    if base == head:
        return head, IndexResult(0, 0, 0)
    if base:
        comparison = await github.compare(name, base, head)
        if not comparison.needs_full:
            return head, await apply_changes(name, head, comparison.files, *rules)
    return head, await index_repo_full(name, head, *rules)


def _ensure_collection() -> None:
    if not vector_store.get_client().collection_exists(settings.collection):
        vector_store.ensure_collection()


async def _claim(pool: AsyncConnectionPool) -> tuple[dict, dict] | None:
    async with pool.connection() as conn:
        job = await jobs.claim(conn)
        if job is None:
            return None
        job = await jobs.merge_queued(conn, job)
        repo = await repos.get_by_id(conn, job["repo_id"])
        await repos.set_status(conn, repo["id"], "indexing", repo["last_error"])
        return job, repo


async def _succeed(pool: AsyncConnectionPool, job: dict, repo: dict, head: str, result: IndexResult) -> None:
    async with pool.connection() as conn:
        row = await jobs.finish(conn, job, head, result.files_changed, result.chunks_upserted, result.chunks_deleted)
        if row is None:
            logger.warning("index job %s was taken over by another worker; dropping this result", job["id"])
            return
        enabled = (await repos.get_by_id(conn, repo["id"]))["enabled"]
        if enabled:
            await repos.mark_indexed(conn, repo["id"], head)
    if not enabled:
        await asyncio.to_thread(vector_store.delete_repo, repo["full_name"])
        return
    JOBS.labels("done").inc()
    if row["kind"] == "push":
        PUSH_TO_SEARCHABLE.observe((row["finished_at"] - row["created_at"]).total_seconds())


async def _fail(pool: AsyncConnectionPool, job: dict, repo: dict, error: Exception) -> None:
    message = f"{type(error).__name__}: {error}"[:500]
    async with pool.connection() as conn:
        enabled = (await repos.get_by_id(conn, repo["id"]))["enabled"]
    if not enabled:
        # The repo was switched off while the job ran. Its points go, and the job ends here: a retry would
        # index a repo nobody wants, and the repo row must not say failed.
        await asyncio.to_thread(vector_store.delete_repo, repo["full_name"])
        async with pool.connection() as conn:
            await jobs.fail(conn, job, "repo disabled")
        return
    async with pool.connection() as conn:
        if job["attempts"] >= settings.index_max_attempts or isinstance(error, github.TreeTruncated):
            if await jobs.fail(conn, job, message):
                await repos.set_status(conn, repo["id"], "failed", message)
                JOBS.labels("failed").inc()
            return
        reset = (
            datetime.fromtimestamp(error.reset_at, timezone.utc)
            if isinstance(error, github.GitHubRateLimited)
            else None
        )
        if await jobs.requeue(conn, job, message, reset, BACKOFF_BASE_S * 2 ** (job["attempts"] - 1)):
            JOBS.labels("retry").inc()


async def _release(pool: AsyncConnectionPool, job: dict) -> None:
    async with pool.connection() as conn:
        await jobs.requeue(conn, job, "worker stopped during the job", None, 0)


async def process_one(pool: AsyncConnectionPool) -> bool:
    claimed = await _claim(pool)
    if claimed is None:
        return False
    job, repo = claimed
    try:
        head, result = await _run(job, repo)
    except asyncio.CancelledError:
        await asyncio.shield(_release(pool, job))
        raise
    except Exception as e:
        logger.warning("index job %s for %s failed: %s", job["id"], repo["full_name"], e)
        if isinstance(e, NotPublic):
            await _remove(pool, repo)
        await _fail(pool, job, repo, e)
    else:
        await _succeed(pool, job, repo, head, result)
    return True


async def _cleanup(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as conn:
        removed = await traces.delete_older_than(conn, RETENTION_DAYS)
        removed += await events.delete_older_than(conn, RETENTION_DAYS)
    logger.info("cleanup removed %d old rows", removed)


def _is_behind(repo: dict, info: dict | None) -> bool:
    if repo["indexed_sha"] is None:
        return True
    pushed_at = info and info["pushed_at"]
    return bool(pushed_at) and datetime.fromisoformat(pushed_at) > repo["indexed_at"]


async def _is_gone(repo: dict, known: dict[str, dict]) -> bool:
    """Whether GitHub says the repo is not public. Not knowing counts as no, so an outage never empties the index."""
    listed = known.get(repo["full_name"].lower())
    if listed:
        return bool(listed.get("private"))
    try:
        return not await github.is_public(repo["full_name"])
    except (github.GitHubRateLimited, httpx.HTTPError, ValueError, KeyError) as e:
        logger.warning("could not check whether %s is still public: %s", repo["full_name"], type(e).__name__)
        return False


async def _remove(pool: AsyncConnectionPool, repo: dict) -> None:
    """Its files are kept in the index and would still be quoted, so all of it goes and the repo is switched off."""
    logger.warning("%s is not public on GitHub, removing it from the index", repo["full_name"])
    await upsert_repo(
        pool, repo["full_name"], False, repo["include_paths"], repo["third_party_paths"], repo["own_work"]
    )


async def reconcile(pool: AsyncConnectionPool) -> int:
    async with pool.connection() as conn:
        enabled = await repos.list_enabled(conn)
    known: dict[str, dict] = {}
    try:
        for owner in sorted({r["full_name"].split("/")[0] for r in enabled}):
            known |= await github.owner_repos(owner)
    except (github.GitHubRateLimited, httpx.HTTPError) as e:
        logger.warning("reconcile skipped: %s", e)
        return 0
    stay = []
    for repo in enabled:
        if await _is_gone(repo, known):
            await _remove(pool, repo)
        else:
            stay.append(repo)
    enabled = stay
    behind = 0
    async with pool.connection() as conn:
        for repo in enabled:
            behind_head = _is_behind(repo, known.get(repo["full_name"].lower()))
            if behind_head and not await jobs.has_queued(conn, repo["id"]):
                await jobs.enqueue(conn, repo["id"], "sweep")
                behind += 1
    logger.info("reconcile: %d repos were behind", behind)
    return behind


def _needs_reindex(before: dict | None, after: dict) -> bool:
    if before is None or not before["enabled"]:
        return True
    return any(before[k] != after[k] for k in ("include_paths", "third_party_paths", "own_work"))


async def upsert_repo(
    pool: AsyncConnectionPool,
    full_name: str,
    enabled: bool,
    include_paths: list[str] | None,
    third_party_paths: list[str] | None = None,
    own_work: bool = False,
) -> dict:
    """Insert or update a repo row, clearing its index on disable or queuing a full index when needed."""
    async with pool.connection() as conn:
        before = await repos.get(conn, full_name)
        if before:
            full_name = before["full_name"]
        repo = await repos.upsert(conn, full_name, enabled, include_paths, third_party_paths, own_work)
        if not enabled:
            await jobs.cancel_queued(conn, repo["id"], "repo disabled")
            await asyncio.to_thread(vector_store.delete_repo, full_name)
            await repos.clear_indexed(conn, repo["id"])
            code_reader.forget(full_name)
            retriever.forget_repo_names()
        elif _needs_reindex(before, repo):
            await jobs.enqueue_full_once(conn, repo["id"])
    return repo


async def apply_repo_list(pool: AsyncConnectionPool) -> None:
    """Queues a full index for each repo that is new in repos.yaml or has other rules there than in the table.
    A repo that was switched off stays off."""
    async with pool.connection() as conn:
        enabled = {row["full_name"] for row in await repos.list_enabled(conn)}
        switched_off = {name.lower() for name in await repos.all_names(conn) if name not in enabled}
    for entry in yaml.safe_load(REPOS_YAML.read_text())["repos"]:
        if entry["repo"].lower() not in switched_off:
            rules = (entry.get("include_paths"), entry.get("third_party_paths"), entry.get("own_work", False))
            await upsert_repo(pool, entry["repo"], True, *rules)


def _created_after(facts: dict, since: str) -> bool:
    created = facts.get("created_at")
    return bool(created) and datetime.fromisoformat(created) > datetime.fromisoformat(since)


async def discover_repos(pool: AsyncConnectionPool) -> int:
    """Adds the owner's new public repos. GitHub sends no event when a personal repo is created, so this polls.
    Forks, archived repos, repos older than DISCOVER_REPOS_SINCE and repos already in the table (enabled or
    not, so one he switched off stays off) are left alone. The repo goes in the way POST /admin/repos adds it."""
    try:
        listed = await github.owner_repos(settings.github_owner)
    except (github.GitHubRateLimited, httpx.HTTPError) as e:
        logger.warning("repo discovery skipped: %s", e)
        return 0
    async with pool.connection() as conn:
        known = {name.lower() for name in await repos.all_names(conn)}
    added = 0
    for key, facts in listed.items():
        if facts["fork"] or facts.get("archived") or facts.get("private") or key in known:
            continue
        if not _created_after(facts, settings.discover_repos_since):
            continue
        try:
            await upsert_repo(pool, facts.get("full_name") or key, True, None)
            added += 1
        except Exception:
            logger.exception("could not add the new repo %s", key)
    logger.info("repo discovery: %d new repos added", added)
    return added


async def _fill_sources() -> None:
    try:
        await code_reader.fill_sources()
    except Exception:
        logger.exception("could not fill the stored source files")


async def run_forever(pool: AsyncConnectionPool) -> None:
    # Its own task, so that index jobs do not wait for it. It ends with the worker.
    filling = asyncio.create_task(_fill_sources())
    try:
        await _work(pool)
    finally:
        filling.cancel()


async def _work(pool: AsyncConnectionPool) -> None:
    migrated = False
    next_stuck_check = next_cleanup = next_reconcile = 0.0
    while True:
        worked = False
        try:
            if not migrated:
                await run_migrations(pool)
                if settings.production:
                    await apply_repo_list(pool)
                migrated = True
            now = time.monotonic()
            if now >= next_stuck_check:
                async with pool.connection() as conn:
                    if count := await jobs.requeue_stuck(conn, STUCK_AFTER_MIN, settings.index_max_attempts):
                        logger.warning("requeued %d stuck index jobs", count)
                next_stuck_check = now + STUCK_CHECK_EVERY_S
            if now >= next_cleanup:
                await _cleanup(pool)
                next_cleanup = now + CLEANUP_EVERY_S
            if now >= next_reconcile:
                next_reconcile = now + settings.repo_discovery_every_s
                try:
                    await discover_repos(pool)
                except Exception:
                    logger.exception("repo discovery failed")
                await reconcile(pool)
            worked = await process_one(pool)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("index worker loop failed")
        if not worked:
            await asyncio.sleep(settings.worker_poll_s)
