import httpx
from fastapi import APIRouter

from src.db import job_stats
from src.db.pool import get_pool

router = APIRouter(prefix="/admin/job-stats")


@router.get("")
async def list_stats(sort: str = "jobs desc", page: int = 1, size: int = 20):
    """How many index jobs each repo had. The first page is page 1."""
    async with get_pool().connection() as conn:
        return {"page": page, "repos": await job_stats.page(conn, sort, page, size)}


@router.get("/{owner}/{name}")
async def repo_stats(owner: str, name: str):
    """The average time of one index job, and the size of the repo on GitHub."""
    async with get_pool().connection() as conn:
        totals = await job_stats.totals(conn, f"{owner}/{name}")
    size_kb = httpx.get(f"https://api.github.com/repos/{owner}/{name}", timeout=10).json()["size"]
    return {
        "jobs": totals["jobs"],
        "average_seconds": round(totals["seconds"] / totals["done"], 2),
        "size_kb": size_kb,
    }
