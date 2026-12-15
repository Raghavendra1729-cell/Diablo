from psycopg import AsyncConnection


async def record(conn: AsyncConnection, delivery_id: str, event: str, repo_full_name: str | None) -> bool:
    """False when this delivery id was seen before."""
    cur = await conn.execute(
        "insert into webhook_events (delivery_id, event, repo_full_name) values (%s, %s, %s) "
        "on conflict (delivery_id) do nothing returning id",
        (delivery_id, event, repo_full_name),
    )
    return await cur.fetchone() is not None


async def delete_older_than(conn: AsyncConnection, days: int) -> int:
    cur = await conn.execute(
        "delete from webhook_events where received_at < now() - make_interval(days => %s)", (days,)
    )
    return cur.rowcount
