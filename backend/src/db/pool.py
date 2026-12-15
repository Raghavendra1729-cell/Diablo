from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.config import settings

_pool: AsyncConnectionPool | None = None


def make_pool() -> AsyncConnectionPool:
    return AsyncConnectionPool(
        settings.database_url,
        min_size=1,
        max_size=5,
        timeout=3,
        kwargs={"row_factory": dict_row},
        open=False,
    )


async def open_pool() -> None:
    global _pool
    _pool = make_pool()
    await _pool.open()


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> AsyncConnectionPool:
    if _pool is None:
        raise RuntimeError("the database pool is not open")
    return _pool
