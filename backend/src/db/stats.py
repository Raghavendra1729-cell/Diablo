from psycopg import AsyncConnection

ERROR_CODES = ("model_unavailable", "model_busy", "rate_limited")


async def _one(conn: AsyncConnection, sql: str) -> dict:
    return await (await conn.execute(sql)).fetchone()


async def _all(conn: AsyncConnection, sql: str) -> list[dict]:
    return await (await conn.execute(sql)).fetchall()


async def repo_rows(conn: AsyncConnection) -> list[dict]:
    return await _all(
        conn, "select full_name, indexed_sha, indexed_at, status, last_error from repos order by full_name"
    )


async def job_counts(conn: AsyncConnection) -> dict[str, int]:
    rows = await _all(conn, "select status, count(*) as n from index_jobs group by status")
    return {r["status"]: r["n"] for r in rows}


async def last_indexed_at(conn: AsyncConnection):
    return (await _one(conn, "select max(indexed_at) as last from repos where indexed_sha is not null"))["last"]


async def push_to_searchable(conn: AsyncConnection) -> dict:
    return await _one(
        conn,
        "select count(*) as n, "
        "percentile_cont(0.5) within group (order by extract(epoch from finished_at - created_at)) as p50, "
        "percentile_cont(0.95) within group (order by extract(epoch from finished_at - created_at)) as p95 "
        "from index_jobs where kind = 'push' and status = 'done' and error is null "
        "and finished_at is not null and created_at > now() - interval '30 days'",
    )


async def chat_latency(conn: AsyncConnection) -> dict:
    return await _one(
        conn,
        "select count(*) as n, "
        "percentile_cont(0.5) within group (order by first_token_ms) filter (where channel = 'web') as ft50, "
        "percentile_cont(0.95) within group (order by first_token_ms) filter (where channel = 'web') as ft95, "
        "percentile_cont(0.5) within group (order by total_ms) as t50, "
        "percentile_cont(0.95) within group (order by total_ms) as t95, "
        "count(*) filter (where fallback) as fallbacks "
        "from traces where error is null and created_at > now() - interval '24 hours'",
    )


async def errors_24h(conn: AsyncConnection) -> dict[str, int]:
    rows = await _all(
        conn,
        "select error, count(*) as n from traces "
        "where error is not null and created_at > now() - interval '24 hours' group by error",
    )
    counted = {r["error"]: r["n"] for r in rows}
    return {code: counted.get(code, 0) for code in ERROR_CODES}
