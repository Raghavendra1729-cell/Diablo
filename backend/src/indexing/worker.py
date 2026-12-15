import asyncio
import logging
import time
from datetime import datetime, timezone

import httpx
from prometheus_client import Counter, Histogram
from psycopg_pool import AsyncConnectionPool

from src.config import settings
from src.db import events, jobs, repos, traces
from src.db.migrate import run_migrations
from src.indexing import github
from src.indexing.indexer import IndexResult, apply_changes, index_repo_full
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
RECONCILE_EVERY_S = 86400
RETENTION_DAYS = 30


async def _run(job: dict, repo: dict) -> tuple[str, IndexResult]:
    """Indexes the head of the default branch as GitHub reports it now, whatever the job was queued for."""
    name = repo["full_name"]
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
        await asyncio.to_thread(vector_store.delete_repo, repo["full_name"])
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
    behind = 0
    async with pool.connection() as conn:
        for repo in enabled:
            if _is_behind(repo, known.get(repo["full_name"].lower())) and not await jobs.has_open(
                conn, repo["id"], ("queued",)
            ):
                await jobs.enqueue(conn, repo["id"], "sweep")
                behind += 1
    logger.info("reconcile: %d repos were behind", behind)
    return behind


async def run_forever(pool: AsyncConnectionPool) -> None:
    migrated = False
    next_stuck_check = next_cleanup = next_reconcile = 0.0
    while True:
        worked = False
        try:
            if not migrated:
                await run_migrations(pool)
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
                next_reconcile = now + RECONCILE_EVERY_S
                await reconcile(pool)
            worked = await process_one(pool)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("index worker loop failed")
        if not worked:
            await asyncio.sleep(settings.worker_poll_s)
