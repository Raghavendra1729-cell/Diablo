"""Helpers for tests that need Postgres. They use a database of their own, named after the configured one plus _test."""

import asyncio

import psycopg
from psycopg.rows import dict_row

from src.config import settings
from src.db.migrate import run_migrations
from src.db.pool import make_pool


def test_url(url: str) -> str:
    base, _, query = url.partition("?")
    server, name = base.rsplit("/", 1)
    if not name.endswith("_test"):
        name += "_test"
    return f"{server}/{name}" + (f"?{query}" if query else "")


# reset() drops the schema, so tests never use the database the app is configured with.
CONFIGURED_URL = settings.database_url
settings.database_url = test_url(CONFIGURED_URL)


def reachable() -> bool:
    name = settings.database_url.partition("?")[0].rsplit("/", 1)[1]
    try:
        with psycopg.connect(CONFIGURED_URL, connect_timeout=3, autocommit=True) as conn:
            if not conn.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
                conn.execute(f'create database "{name}"')
        return True
    except psycopg.OperationalError:
        return False


def reset() -> None:
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        conn.execute("drop schema public cascade")
        conn.execute("create schema public")

    async def nothing(pool):
        return None

    run(nothing)


def query(sql: str, params=()) -> list[dict]:
    with psycopg.connect(settings.database_url, autocommit=True, row_factory=dict_row) as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


def add_repo(full_name="me/demo", include=None, enabled=True, indexed_sha=None) -> int:
    row = query(
        "insert into repos (full_name, include_paths, enabled, indexed_sha) values (%s, %s, %s, %s) returning id",
        (full_name, include, enabled, indexed_sha),
    )
    return row[0]["id"]


def add_job(repo_id, kind="push") -> int:
    row = query("insert into index_jobs (repo_id, kind) values (%s, %s) returning id", (repo_id, kind))
    return row[0]["id"]


def run(fn):
    """Runs `await fn(pool)` on a fresh migrated pool."""

    async def main():
        pool = make_pool()
        await pool.open()
        try:
            await run_migrations(pool)
            return await fn(pool)
        finally:
            await pool.close()

    return asyncio.run(main())
