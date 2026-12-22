import argparse
import asyncio
import logging
from pathlib import Path

import yaml

from src.indexing import github
from src.indexing.indexer import IndexResult, index_local_full, index_repo_full
from src.vectordb import vector_store

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
REPOS_YAML = Path(__file__).resolve().parent.parent.parent / "repos.yaml"


async def index_repo(
    repo: str,
    sha: str | None,
    include_paths: list[str] | None,
    third_party_paths: list[str] | None = None,
    own_work: bool = False,
) -> IndexResult:
    if sha is None:
        sha = (await github.commit(repo, "HEAD"))[0]
    return await index_repo_full(repo, sha, include_paths, third_party_paths, own_work)


def _rules(repo: str) -> dict:
    """What repos.yaml says about a repo, or nothing when it is not listed."""
    entries = yaml.safe_load(REPOS_YAML.read_text())["repos"]
    return next((e for e in entries if e["repo"].lower() == repo.lower()), {})


async def _save_indexed(conn, entry: dict, sha: str) -> None:
    from src.db import repos

    row = await repos.upsert(
        conn,
        entry["repo"],
        True,
        entry.get("include_paths"),
        entry.get("third_party_paths"),
        entry.get("own_work", False),
    )
    await repos.mark_indexed(conn, row["id"], sha)


async def index_and_record(repo: str, sha: str | None, include_paths: list[str] | None) -> IndexResult:
    """index-repo writes to Qdrant without a job, so it also writes the repos row the status page reads."""
    from src.db import pool as db
    from src.db.migrate import run_migrations

    entry = {**_rules(repo), "repo": repo}
    if include_paths:
        entry["include_paths"] = include_paths
    if sha is None:
        sha = (await github.commit(repo, "HEAD"))[0]
    result = await index_repo(
        repo, sha, entry.get("include_paths"), entry.get("third_party_paths"), entry.get("own_work", False)
    )
    await db.open_pool()
    try:
        await run_migrations(db.get_pool())
        async with db.get_pool().connection() as conn:
            await _save_indexed(conn, entry, sha)
    finally:
        await db.close_pool()
    return result


async def record_indexed() -> list[str]:
    """Writes the repos row for every repo of repos.yaml that is in Qdrant but has no indexed commit in
    Postgres. Nothing is embedded again; the commit is the one stored with the repo's card."""
    from src.db import pool as db
    from src.db import repos
    from src.db.migrate import run_migrations

    entries = [e for e in yaml.safe_load(REPOS_YAML.read_text())["repos"] if e.get("enabled", True)]
    added = []
    await db.open_pool()
    try:
        await run_migrations(db.get_pool())
        async with db.get_pool().connection() as conn:
            for entry in entries:
                row = await repos.get(conn, entry["repo"])
                if row and row["indexed_sha"]:
                    continue
                card = await asyncio.to_thread(vector_store.stored_file, entry["repo"], "")
                if card is None:
                    continue
                await _save_indexed(conn, {**entry, "repo": row["full_name"] if row else entry["repo"]}, card["sha"])
                added.append(entry["repo"])
                print(f"{entry['repo']}: recorded at {card['sha'][:8]}")
    finally:
        await db.close_pool()
    return added


async def index_corpus(corpus_path: str) -> dict[str, IndexResult]:
    entries = yaml.safe_load(Path(corpus_path).read_text())["repos"]
    results = {}
    for entry in entries:
        rules = (entry.get("include_paths"), entry.get("third_party_paths"), entry.get("own_work", False))
        if entry.get("local"):
            results[entry["repo"]] = await index_local_full(entry["repo"], REPO_ROOT, *rules)
        else:
            results[entry["repo"]] = await index_repo(entry["repo"], entry["sha"], *rules)
        print(f"{entry['repo']}: {results[entry['repo']]}")
    return results


async def rebuild(now: bool) -> None:
    """Loads repos.yaml into Postgres and queues one full index job per enabled repo."""
    from src.db import jobs
    from src.db import pool as db
    from src.db.migrate import run_migrations
    from src.indexing import worker

    entries = yaml.safe_load(REPOS_YAML.read_text())["repos"]
    await db.open_pool()
    try:
        pool = db.get_pool()
        await run_migrations(pool)
        for entry in entries:
            enabled = entry.get("enabled", True)
            repo = await worker.upsert_repo(
                pool,
                entry["repo"],
                enabled,
                entry.get("include_paths"),
                entry.get("third_party_paths"),
                entry.get("own_work", False),
            )
            if enabled:
                async with pool.connection() as conn:
                    job_id = await jobs.enqueue_full_once(conn, repo["id"])
                print(f"{entry['repo']}: queued job {job_id}")
        if now:
            while await worker.process_one(pool):
                pass
    finally:
        await db.close_pool()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m src.indexing.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("index-repo", help="index one repo at a commit (default: head of the default branch)")
    one.add_argument("repo", help="OWNER/NAME")
    one.add_argument("--sha")
    one.add_argument("--include", nargs="+", metavar="PATH", help="only index files under these prefixes")
    corpus = commands.add_parser(
        "index-corpus",
        help="index every repo of a corpus yaml at its pinned sha, or from this checkout for local entries",
    )
    corpus.add_argument("corpus_path")
    again = commands.add_parser("rebuild", help="queue a full index of every repo in repos.yaml")
    again.add_argument("--now", action="store_true", help="run the jobs here instead of leaving them to the worker")
    commands.add_parser("record-indexed", help="write the repos rows of indexed repos that have none")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    vector_store.ensure_collection()
    if args.command == "index-repo":
        print(asyncio.run(index_and_record(args.repo, args.sha, args.include)))
    elif args.command == "record-indexed":
        asyncio.run(record_indexed())
    elif args.command == "rebuild":
        asyncio.run(rebuild(args.now))
    else:
        asyncio.run(index_corpus(args.corpus_path))


if __name__ == "__main__":
    main()
