import httpx

from src.db import jobs, repos
from src.db.pool import get_pool
from src.indexing import github, worker


class NotPublic(Exception):
    pass


class SwitchedOff(Exception):
    """Only the jobs of enabled repos are ever run."""


async def _refuse_private(full_name: str) -> None:
    """When GitHub cannot be asked the repo is accepted: the job checks again before it reads a file."""
    try:
        public = await github.is_public(full_name)
    except (github.GitHubRateLimited, httpx.HTTPError, ValueError, KeyError):
        return
    if not public:
        raise NotPublic(full_name)


async def upsert_repo(
    full_name: str,
    enabled: bool,
    include_paths: list[str] | None,
    third_party_paths: list[str] | None = None,
    own_work: bool = False,
) -> dict:
    if enabled:
        await _refuse_private(full_name)
    return await worker.upsert_repo(get_pool(), full_name, enabled, include_paths, third_party_paths, own_work)


async def queue_full(full_name: str) -> int | None:
    """None if the repo is unknown."""
    async with get_pool().connection() as conn:
        repo = await repos.get(conn, full_name)
        if repo is None:
            return None
        if not repo["enabled"]:
            raise SwitchedOff(full_name)
        return await jobs.enqueue_full_once(conn, repo["id"])


async def list_jobs(status: str | None) -> list[dict]:
    async with get_pool().connection() as conn:
        return await jobs.list_jobs(conn, status)


async def retry_job(job_id: int) -> bool:
    async with get_pool().connection() as conn:
        return await jobs.retry_failed(conn, job_id)
