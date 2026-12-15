import asyncio

from src.db import jobs, repos
from src.db.pool import get_pool
from src.vectordb import vector_store


async def upsert_repo(
    full_name: str,
    enabled: bool,
    include_paths: list[str] | None,
    third_party_paths: list[str] | None = None,
    own_work: bool = False,
) -> dict:
    async with get_pool().connection() as conn:
        before = await repos.get(conn, full_name)
        if before:
            full_name = before["full_name"]
        repo = await repos.upsert(conn, full_name, enabled, include_paths, third_party_paths, own_work)
        if not enabled:
            await jobs.cancel_queued(conn, repo["id"], "repo disabled")
            await asyncio.to_thread(vector_store.delete_repo, full_name)
            await repos.clear_indexed(conn, repo["id"])
        elif _needs_reindex(before, repo):
            await jobs.enqueue_full_once(conn, repo["id"])
    return repo


def _needs_reindex(before: dict | None, after: dict) -> bool:
    if before is None or not before["enabled"]:
        return True
    return any(before[k] != after[k] for k in ("include_paths", "third_party_paths", "own_work"))


async def queue_full(full_name: str) -> int | None:
    """None if the repo is unknown."""
    async with get_pool().connection() as conn:
        repo = await repos.get(conn, full_name)
        if repo is None:
            return None
        return await jobs.enqueue_full_once(conn, repo["id"])


async def list_jobs(status: str | None) -> list[dict]:
    async with get_pool().connection() as conn:
        return await jobs.list_jobs(conn, status)


async def retry_job(job_id: int) -> bool:
    async with get_pool().connection() as conn:
        return await jobs.retry_failed(conn, job_id)
