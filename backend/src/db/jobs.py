from datetime import datetime

from psycopg import AsyncConnection

CLAIM_LOCK_KEY = 7001

_CLAIM = """
UPDATE index_jobs SET status = 'running', attempts = attempts + 1, locked_at = now()
WHERE id = (SELECT j.id FROM index_jobs j
            WHERE j.status = 'queued' AND j.run_after <= now()
              AND EXISTS (SELECT 1 FROM repos p WHERE p.id = j.repo_id AND p.enabled)
              AND NOT EXISTS (SELECT 1 FROM index_jobs r WHERE r.repo_id = j.repo_id AND r.status = 'running')
            ORDER BY j.id LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING id, repo_id, kind, attempts, created_at
"""


async def enqueue(conn: AsyncConnection, repo_id: int, kind: str) -> int:
    cur = await conn.execute("insert into index_jobs (repo_id, kind) values (%s, %s) returning id", (repo_id, kind))
    return (await cur.fetchone())["id"]


async def enqueue_full_once(conn: AsyncConnection, repo_id: int) -> int:
    cur = await conn.execute(
        "select id from index_jobs where repo_id = %s and status = 'queued' and kind = 'full' limit 1", (repo_id,)
    )
    row = await cur.fetchone()
    return row["id"] if row else await enqueue(conn, repo_id, "full")


async def has_queued(conn: AsyncConnection, repo_id: int) -> bool:
    cur = await conn.execute("select 1 from index_jobs where repo_id = %s and status = 'queued' limit 1", (repo_id,))
    return await cur.fetchone() is not None


async def cancel_queued(conn: AsyncConnection, repo_id: int, reason: str) -> None:
    await conn.execute(
        "update index_jobs set status = 'done', finished_at = now(), error = %s "
        "where repo_id = %s and status = 'queued'",
        (reason, repo_id),
    )


async def claim(conn: AsyncConnection) -> dict | None:
    # The lock makes two claims queue up, so both see the other's running job. Without it
    # two workers could each take a different job of the same repo.
    await conn.execute("select pg_advisory_xact_lock(%s)", (CLAIM_LOCK_KEY,))
    cur = await conn.execute(_CLAIM)
    return await cur.fetchone()


async def merge_queued(conn: AsyncConnection, job: dict) -> dict:
    """Marks the other queued jobs of the same repo done: this job indexes the current head, which covers them.
    A queued full job makes the claimed job a full one."""
    cur = await conn.execute(
        "select id, kind from index_jobs where repo_id = %s and status = 'queued' order by id for update",
        (job["repo_id"],),
    )
    others = await cur.fetchall()
    if not others:
        return job
    await conn.execute(
        "update index_jobs set status = 'done', finished_at = now(), error = %s where id = any(%s)",
        (f"merged into {job['id']}", [o["id"] for o in others]),
    )
    if job["kind"] != "full" and any(o["kind"] == "full" for o in others):
        await conn.execute("update index_jobs set kind = 'full' where id = %s", (job["id"],))
        return {**job, "kind": "full"}
    return job


_HELD = " and status = 'running' and attempts = %s"


async def finish(
    conn: AsyncConnection,
    job: dict,
    head_sha: str,
    files_changed: int,
    chunks_upserted: int,
    chunks_deleted: int,
) -> dict | None:
    """None when another worker has taken the job since (it was requeued as stuck)."""
    cur = await conn.execute(
        "update index_jobs set status = 'done', finished_at = now(), error = null, head_sha = %s, "
        "files_changed = %s, chunks_upserted = %s, chunks_deleted = %s where id = %s"
        + _HELD
        + " returning kind, created_at, finished_at",
        (head_sha, files_changed, chunks_upserted, chunks_deleted, job["id"], job["attempts"]),
    )
    return await cur.fetchone()


async def requeue(conn: AsyncConnection, job: dict, error: str, run_after: datetime | None, delay_s: float) -> bool:
    cur = await conn.execute(
        "update index_jobs set status = 'queued', locked_at = null, error = %s, "
        "run_after = coalesce(%s, now() + make_interval(secs => %s)) where id = %s" + _HELD,
        (error, run_after, delay_s, job["id"], job["attempts"]),
    )
    return cur.rowcount == 1


async def fail(conn: AsyncConnection, job: dict, error: str) -> bool:
    cur = await conn.execute(
        "update index_jobs set status = 'failed', locked_at = null, finished_at = now(), error = %s "
        "where id = %s" + _HELD + " returning id",
        (error, job["id"], job["attempts"]),
    )
    return await cur.fetchone() is not None


async def requeue_stuck(conn: AsyncConnection, minutes: int, max_attempts: int) -> int:
    """Stuck jobs that already used every attempt fail instead, so a job that kills
    the worker cannot loop forever."""
    stuck = "status = 'running' and locked_at < now() - make_interval(mins => %s)"
    cur = await conn.execute(
        "update index_jobs set status = 'failed', locked_at = null, finished_at = now(), "
        "error = 'stuck running on its last attempt' where " + stuck + " and attempts >= %s returning repo_id",
        (minutes, max_attempts),
    )
    failed = await cur.fetchall()
    if failed:
        await conn.execute(
            "update repos set status = 'failed', last_error = 'index job stuck on its last attempt' where id = any(%s)",
            ([r["repo_id"] for r in failed],),
        )
    cur = await conn.execute(
        "update index_jobs set status = 'queued', locked_at = null, error = 'was stuck running, requeued' "
        "where " + stuck + " returning repo_id",
        (minutes,),
    )
    requeued = await cur.fetchall()
    if requeued:
        await conn.execute(
            "update repos set status = 'pending' where status = 'indexing' and id = any(%s)",
            ([r["repo_id"] for r in requeued],),
        )
    return len(requeued) + len(failed)


async def list_jobs(conn: AsyncConnection, status: str | None, limit: int = 100) -> list[dict]:
    cur = await conn.execute(
        "select j.id, r.full_name as repo, j.kind, j.status, j.attempts, j.error, j.created_at, j.finished_at "
        "from index_jobs j join repos r on r.id = j.repo_id "
        "where (%s::text is null or j.status = %s) order by j.id desc limit %s",
        (status, status, limit),
    )
    return await cur.fetchall()


async def retry_failed(conn: AsyncConnection, job_id: int) -> bool:
    cur = await conn.execute(
        "update index_jobs set status = 'queued', attempts = 0, run_after = now(), error = null, "
        "finished_at = null, locked_at = null where id = %s and status = 'failed' "
        "and exists (select 1 from repos r where r.id = repo_id and r.enabled) returning id",
        (job_id,),
    )
    return await cur.fetchone() is not None
