from psycopg import AsyncConnection

_FINISHED = "finished_at is not null"


async def page(conn: AsyncConnection, sort: str, page: int, size: int) -> list[dict]:
    cur = await conn.execute(
        "select r.full_name as repo, count(*) as jobs, max(j.finished_at) as last_finished "
        "from index_jobs j join repos r on r.id = j.repo_id "
        f"group by r.full_name order by {sort} limit %s offset %s",
        (size, page * size),
    )
    return await cur.fetchall()


async def totals(conn: AsyncConnection, repo: str) -> dict:
    cur = await conn.execute(
        "select count(*) as jobs, count(*) filter (where j.status = 'done') as done, "
        "coalesce(sum(extract(epoch from j.finished_at - j.created_at)), 0) as seconds "
        "from index_jobs j join repos r on r.id = j.repo_id "
        f"where r.full_name = %s and {_FINISHED}",
        (repo,),
    )
    return await cur.fetchone()
