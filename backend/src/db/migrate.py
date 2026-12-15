import asyncio
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

MIGRATIONS = Path(__file__).parent / "migrations"
LOCK_KEY = 7000


async def run_migrations(pool: AsyncConnectionPool) -> list[str]:
    """Applies every migration file not yet recorded, each in its own transaction."""
    async with pool.connection() as conn:
        await conn.execute("select pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        await conn.execute(
            "create table if not exists schema_migrations"
            "(version text primary key, applied_at timestamptz not null default now())"
        )
    applied = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        async with pool.connection() as conn:
            await conn.execute("select pg_advisory_xact_lock(%s)", (LOCK_KEY,))
            cur = await conn.execute("select 1 from schema_migrations where version = %s", (path.stem,))
            if await cur.fetchone():
                continue
            await conn.execute(path.read_text())
            await conn.execute("insert into schema_migrations(version) values (%s)", (path.stem,))
            applied.append(path.stem)
    return applied


async def _main() -> None:
    from src.db import pool as db

    await db.open_pool()
    try:
        print("applied:", await run_migrations(db.get_pool()) or "nothing new")
    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(_main())
