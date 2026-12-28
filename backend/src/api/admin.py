from fastapi import APIRouter, Depends, HTTPException

from src.api.deps import require_admin
from src.api.schemas import ReindexRequest, RepoUpsert
from src.services import admin_service

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])


@router.post("/repos")
async def upsert_repo(body: RepoUpsert):
    try:
        repo = await admin_service.upsert_repo(
            body.full_name, body.enabled, body.include_paths, body.third_party_paths, body.own_work
        )
    except admin_service.NotPublic:
        raise HTTPException(409, "GitHub has no public repo with this name")
    return {k: repo[k] for k in ("full_name", "enabled", "include_paths")}


@router.post("/reindex")
async def reindex(body: ReindexRequest):
    try:
        job_id = await admin_service.queue_full(body.repo)
    except admin_service.SwitchedOff:
        raise HTTPException(409, "This repo is switched off")
    if job_id is None:
        raise HTTPException(404, "Unknown repo")
    return {"job_id": job_id}


@router.get("/jobs")
async def list_jobs(status: str | None = None):
    return await admin_service.list_jobs(status)


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: int):
    if not await admin_service.retry_job(job_id):
        raise HTTPException(409, "Only a failed job of an enabled repo can be retried")
    return {"job_id": job_id, "status": "queued"}
