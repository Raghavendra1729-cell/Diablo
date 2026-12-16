import hmac

from fastapi import APIRouter, Depends, Header, HTTPException

from src.api.schemas import ReindexRequest, RepoUpsert
from src.config import settings
from src.services import admin_service


def _bearer(authorization: str) -> str:
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def require_admin(x_admin_key: str = Header(""), authorization: str = Header("")) -> None:
    """The key comes in X-Admin-Key, or as a bearer token because Prometheus can only send Authorization."""
    if not settings.admin_enabled:
        raise HTTPException(404, "Not Found")
    key = settings.admin_key.encode()
    sent_header = hmac.compare_digest(x_admin_key.encode(), key)
    sent_bearer = hmac.compare_digest(_bearer(authorization).encode(), key)
    if not (sent_header or sent_bearer):
        raise HTTPException(401, "Wrong admin key")


def require_metrics(x_admin_key: str = Header(""), authorization: str = Header("")) -> None:
    """/metrics only: the admin key as above, or METRICS_TOKEN as a bearer token. Nothing else takes the token."""
    if not (settings.admin_enabled or settings.metrics_token_enabled):
        raise HTTPException(404, "Not Found")
    bearer = _bearer(authorization).encode()
    if settings.admin_enabled:
        key = settings.admin_key.encode()
        if hmac.compare_digest(x_admin_key.encode(), key) or hmac.compare_digest(bearer, key):
            return
    if settings.metrics_token_enabled and hmac.compare_digest(bearer, settings.metrics_token.encode()):
        return
    raise HTTPException(401, "Wrong key")


router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])


@router.post("/repos")
async def upsert_repo(body: RepoUpsert):
    repo = await admin_service.upsert_repo(
        body.full_name, body.enabled, body.include_paths, body.third_party_paths, body.own_work
    )
    return {k: repo[k] for k in ("full_name", "enabled", "include_paths")}


@router.post("/reindex")
async def reindex(body: ReindexRequest):
    job_id = await admin_service.queue_full(body.repo)
    if job_id is None:
        raise HTTPException(404, "Unknown repo")
    return {"job_id": job_id}


@router.get("/jobs")
async def list_jobs(status: str | None = None):
    return await admin_service.list_jobs(status)


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: int):
    if not await admin_service.retry_job(job_id):
        raise HTTPException(409, "Only a failed job can be retried")
    return {"job_id": job_id, "status": "queued"}
