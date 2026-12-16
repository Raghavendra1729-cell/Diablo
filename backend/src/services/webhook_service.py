"""GitHub push webhooks. A push to the default branch of an indexed repo queues one index job for that repo
only; the worker then asks GitHub for the head and indexes what changed. If a job for the repo is already
queued, the push is not queued a second time (debounce), and a repeated delivery id is ignored. Pushes to other
branches, to repos that are not indexed, and every other event type are acknowledged and ignored.
"""

import hashlib
import hmac
import json
import logging

from prometheus_client import Counter

from src.config import settings
from src.db import events, jobs, repos
from src.db.pool import get_pool

logger = logging.getLogger(__name__)

WEBHOOKS = Counter("diablo_webhooks", "GitHub webhook deliveries", ["result"])

IGNORED = {"queued": False, "reason": "ignored"}


def signature_ok(raw_body: bytes, header: str | None) -> bool:
    if not settings.github_webhook_secret or not header:
        return False
    expected = "sha256=" + hmac.new(settings.github_webhook_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


def _result(status: int, body: dict, counted: str) -> tuple[int, dict]:
    WEBHOOKS.labels(counted).inc()
    return status, body


async def handle(event: str, delivery_id: str | None, raw_body: bytes, signature: str | None) -> tuple[int, dict]:
    """Returns (http status, json body). A push is only a hint: the worker asks GitHub for the head."""
    if not signature_ok(raw_body, signature):
        return _result(401, {"detail": "Invalid signature"}, "rejected")
    if event == "ping":
        return _result(200, IGNORED, "ignored")
    if event != "push":
        return _result(200, IGNORED, "ignored")
    if not delivery_id:
        return _result(400, {"detail": "Missing X-GitHub-Delivery"}, "rejected")
    try:
        payload = json.loads(raw_body)
        full_name = payload["repository"]["full_name"]
        ref, default_branch = payload["ref"], payload["repository"]["default_branch"]
    except (ValueError, KeyError, TypeError):
        return _result(400, {"detail": "Unreadable push payload"}, "rejected")

    async with get_pool().connection() as conn:
        if not await events.record(conn, delivery_id, event, full_name):
            return _result(200, {"queued": False, "reason": "duplicate"}, "duplicate")
        repo = await repos.get(conn, full_name)
        if repo is None or not repo["enabled"] or payload.get("deleted") or ref != f"refs/heads/{default_branch}":
            return _result(200, IGNORED, "ignored")
        if await jobs.has_open(conn, repo["id"], ("queued",)):
            return _result(200, {"queued": False, "reason": "already_queued"}, "already_queued")
        job_id = await jobs.enqueue(conn, repo["id"], "push")
    return _result(200, {"queued": True, "job_id": job_id}, "queued")
