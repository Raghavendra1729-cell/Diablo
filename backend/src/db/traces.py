from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def save(
    conn: AsyncConnection,
    request_id: str,
    channel: str,
    stages: list[dict],
    chunks: list[dict],
    provider: str | None,
    fallback: bool,
    first_token_ms: int | None,
    total_ms: int | None,
    error: str | None = None,
    tools: list[dict] | None = None,
) -> None:
    await conn.execute(
        """
        insert into traces (request_id, channel, stages, chunks, provider, fallback, first_token_ms, total_ms, error, tools)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (request_id) do nothing
        """,
        (
            request_id,
            channel,
            Jsonb(stages),
            Jsonb(chunks),
            provider,
            fallback,
            first_token_ms,
            total_ms,
            error,
            Jsonb(tools or []),
        ),
    )


async def get(conn: AsyncConnection, request_id: str) -> dict | None:
    cur = await conn.execute("select * from traces where request_id = %s", (request_id,))
    return await cur.fetchone()


async def delete_older_than(conn: AsyncConnection, days: int) -> int:
    cur = await conn.execute("delete from traces where created_at < now() - make_interval(days => %s)", (days,))
    return cur.rowcount
