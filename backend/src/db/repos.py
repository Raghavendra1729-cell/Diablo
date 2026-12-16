from psycopg import AsyncConnection


async def get(conn: AsyncConnection, full_name: str) -> dict | None:
    cur = await conn.execute("select * from repos where lower(full_name) = lower(%s)", (full_name,))
    return await cur.fetchone()


async def get_by_id(conn: AsyncConnection, repo_id: int) -> dict | None:
    cur = await conn.execute("select * from repos where id = %s", (repo_id,))
    return await cur.fetchone()


async def all_names(conn: AsyncConnection) -> list[str]:
    """Every repo the table knows, enabled or not."""
    cur = await conn.execute("select full_name from repos")
    return [r["full_name"] for r in await cur.fetchall()]


async def indexed_info(conn: AsyncConnection, full_names: list[str]) -> list[dict]:
    """When and at which commit each of these repos was last indexed (case does not matter)."""
    cur = await conn.execute(
        "select full_name, indexed_sha, indexed_at from repos "
        "where lower(full_name) = any(%s) and indexed_sha is not null order by full_name",
        ([n.lower() for n in full_names],),
    )
    return await cur.fetchall()


async def list_enabled(conn: AsyncConnection) -> list[dict]:
    cur = await conn.execute("select * from repos where enabled order by id")
    return await cur.fetchall()


async def upsert(
    conn: AsyncConnection,
    full_name: str,
    enabled: bool,
    include_paths: list[str] | None,
    third_party_paths: list[str] | None,
    own_work: bool,
) -> dict:
    cur = await conn.execute(
        """
        insert into repos (full_name, enabled, include_paths, third_party_paths, own_work)
        values (%s, %s, %s, %s, %s)
        on conflict (full_name) do update set
            enabled = excluded.enabled,
            include_paths = excluded.include_paths,
            third_party_paths = excluded.third_party_paths,
            own_work = excluded.own_work
        returning *
        """,
        (full_name, enabled, include_paths, third_party_paths, own_work),
    )
    return await cur.fetchone()


async def set_status(conn: AsyncConnection, repo_id: int, status: str, last_error: str | None = None) -> None:
    await conn.execute("update repos set status = %s, last_error = %s where id = %s", (status, last_error, repo_id))


async def mark_indexed(conn: AsyncConnection, repo_id: int, sha: str) -> None:
    await conn.execute(
        "update repos set indexed_sha = %s, indexed_at = now(), status = 'ok', last_error = null where id = %s",
        (sha, repo_id),
    )


async def clear_indexed(conn: AsyncConnection, repo_id: int) -> None:
    await conn.execute(
        "update repos set indexed_sha = null, indexed_at = null, status = 'pending', last_error = null where id = %s",
        (repo_id,),
    )
