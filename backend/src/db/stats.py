from psycopg import AsyncConnection

HISTORY_DAYS = 14
# Answer times are counted per whole second: 0 to 1 s, 1 to 2 s and so on, and one last group for the rest.
LAST_SECOND = 10
ERROR_CODES = ("model_unavailable", "model_busy", "rate_limited")
# Job matches are traced too, but they take longer and are not answers.
CHATS = "channel in ('web', 'voice')"


async def _one(conn: AsyncConnection, sql: str) -> dict:
    return await (await conn.execute(sql)).fetchone()


async def _all(conn: AsyncConnection, sql: str) -> list[dict]:
    return await (await conn.execute(sql)).fetchall()


async def repo_rows(conn: AsyncConnection) -> list[dict]:
    return await _all(
        conn, "select full_name, indexed_sha, indexed_at, status from repos where enabled order by full_name"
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
        f"from traces where {CHATS} and error is null and created_at > now() - interval '24 hours'",
    )


async def errors_24h(conn: AsyncConnection) -> dict[str, int]:
    rows = await _all(
        conn,
        "select error, count(*) as n from traces "
        f"where {CHATS} and error is not null and created_at > now() - interval '24 hours' group by error",
    )
    counted = {r["error"]: r["n"] for r in rows}
    return {code: counted.get(code, 0) for code in ERROR_CODES}


async def answer_counts(conn: AsyncConnection) -> dict:
    """Answered chats (no error) in the last day, the last week and ever."""
    return await _one(
        conn,
        "select count(*) filter (where created_at > now() - interval '24 hours') as d1, "
        "count(*) filter (where created_at > now() - interval '7 days') as d7, "
        f"count(*) as total from traces where {CHATS} and error is null",
    )


async def tool_calls_7d(conn: AsyncConnection) -> list[dict]:
    return await _all(
        conn,
        "select t->>'name' as name, count(*) as calls, count(*) filter (where (t->>'ok')::boolean) as ok "
        "from traces, jsonb_array_elements(tools) as t "
        "where created_at > now() - interval '7 days' group by 1 order by calls desc, name",
    )


async def webhook_activity(conn: AsyncConnection) -> dict:
    return await _one(
        conn,
        "select max(received_at) as last, "
        "count(*) filter (where received_at > now() - interval '7 days') as d7 from webhook_events",
    )


async def answers_by_day(conn: AsyncConnection) -> list[dict]:
    """Answered chats per UTC day, oldest first, today last. Days without any are in the list with 0."""
    cur = await conn.execute(
        "select d::date as day, count(t.request_id) as answers "
        "from generate_series((now() at time zone 'UTC')::date - (%s - 1), (now() at time zone 'UTC')::date, "
        "interval '1 day') as d "
        f"left join traces t on {CHATS} and t.error is null and (t.created_at at time zone 'UTC')::date = d::date "
        "group by 1 order by 1",
        (HISTORY_DAYS,),
    )
    return await cur.fetchall()


async def answers_by_second(conn: AsyncConnection) -> list[int]:
    """How many stored answers took 0 to 1 s, 1 to 2 s and so on. The last number is everything from LAST_SECOND up."""
    cur = await conn.execute(
        "select least(total_ms / 1000, %s) as second, count(*) as n from traces "
        f"where {CHATS} and error is null and total_ms is not null group by 1",
        (LAST_SECOND,),
    )
    counted = {r["second"]: r["n"] for r in await cur.fetchall()}
    return [counted.get(second, 0) for second in range(LAST_SECOND + 1)]
