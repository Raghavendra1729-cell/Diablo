"""Embeds repository files and cards and upserts them into Qdrant.
Collection creation and whole-repo deletes also happen in worker and cli."""

import asyncio
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from prometheus_client import Counter
from qdrant_client import models

from src.embeddings import embedder
from src.indexing import cards, github
from src.indexing.chunker import chunk_prose
from src.indexing.filters import MAX_FILE_BYTES, is_indexable, looks_like_secret
from src.indexing.github import LOCAL_SHA, FileChange
from src.vectordb import vector_store

logger = logging.getLogger(__name__)

SECRET_SKIPS = Counter(
    "diablo_index_secret_skips", "Files left out of the index because they matched the secrets filter"
)

FILE_CONCURRENCY = 8
EMBED_BATCH = 32
PROFILE_DIR = "backend/data/"


@dataclass
class IndexResult:
    files_changed: int = 0
    chunks_upserted: int = 0
    chunks_deleted: int = 0


@dataclass
class _Run:
    repo: str
    sha: str
    include_paths: list[str] | None
    third_party_paths: list[str] | None
    own_work: bool
    is_fork: bool
    description: str | None
    local: bool
    result: IndexResult
    created_at: str | None = None

    @property
    def short_repo(self) -> str:
        return self.repo.rsplit("/", 1)[-1]

    def origin(self, path: str) -> str:
        return cards.origin_of(path, self.is_fork, self.own_work, self.third_party_paths)


def kind_of(path: str) -> str:
    if path.startswith(PROFILE_DIR) and _is_prose(path):
        return "profile"
    return "doc" if _is_prose(path) else "file_card"


def _is_prose(path: str) -> bool:
    return path.lower().endswith((".md", ".mdx"))


def _embed(texts: list[str]) -> tuple[list[list[float]], list[dict]]:
    dense: list[list[float]] = []
    sparse: list[dict] = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start : start + EMBED_BATCH]
        dense += embedder.embed_texts(batch)
        sparse += embedder.embed_texts_sparse(batch)
    return dense, sparse


def _point(
    repo: str, path: str, chunk_index: int, dense: list[float], sparse: dict, payload: dict
) -> models.PointStruct:
    return models.PointStruct(
        id=vector_store.chunk_id(repo, path, chunk_index),
        vector={"dense": dense, "sparse": models.SparseVector(**sparse)},
        payload={"repo": repo, "path": path, "chunk_index": chunk_index, **payload},
    )


async def _prose_points(run: _Run, path: str, blob_sha: str, text: str) -> list[models.PointStruct]:
    chunks = chunk_prose(text)
    texts = [f"{c.heading}\n{c.text}" if c.heading else c.text for c in chunks]
    search_texts = [f"{run.short_repo} {path}\n{t}" for t in texts]
    dense, sparse = await asyncio.to_thread(_embed, search_texts)
    common = {"sha": run.sha, "blob_sha": blob_sha, "kind": kind_of(path), "origin": run.origin(path)}
    return [
        _point(
            run.repo,
            path,
            c.index,
            d,
            s,
            {**common, "start_line": c.start_line, "end_line": c.end_line, "text": t},
        )
        for c, t, d, s in zip(chunks, texts, dense, sparse)
    ]


async def _card_points(run: _Run, path: str, blob_sha: str, text: str) -> list[models.PointStruct]:
    language = cards.language_of(path)
    found = cards.symbols(path, text)
    needs = cards.dependencies(path, text)
    lines = len(text.splitlines())
    card = cards.file_card_text(run.short_repo, path, language, lines, found, needs)
    dense, sparse = await asyncio.to_thread(_embed, [card])
    payload = {
        "sha": run.sha,
        "blob_sha": blob_sha,
        "kind": "file_card",
        "origin": run.origin(path),
        "start_line": 1,
        "end_line": lines,
        "text": card,
        "language": language,
        "lines": lines,
        "size": len(text.encode()),
        "symbols": found,
        vector_store.SOURCE: text,
    }
    if needs:
        payload["dependencies"] = needs
    return [_point(run.repo, path, 0, dense[0], sparse[0], payload)]


async def _write_file(run: _Run, path: str, blob_sha: str, text: str | None) -> None:
    if text is not None and looks_like_secret(text):
        logger.info("skipped %s/%s: matches the secrets filter", run.repo, path)
        SECRET_SKIPS.inc()
        text = None
    points = []
    if text is not None and text.strip():
        make = _prose_points if _is_prose(path) else _card_points
        points = await make(run, path, blob_sha, text)
    if not points:
        run.result.chunks_deleted += await asyncio.to_thread(vector_store.delete_by_file, run.repo, path)
        return
    # The old tail goes first and chunk 0 is written last, so a crash in between never leaves a file that looks current.
    run.result.chunks_deleted += await asyncio.to_thread(vector_store.delete_file_tail, run.repo, path, len(points))
    await asyncio.to_thread(vector_store.upsert, points[::-1])
    run.result.chunks_upserted += len(points)


async def _is_current(run: _Run, path: str, blob_sha: str) -> bool:
    stored = await asyncio.to_thread(vector_store.stored_file, run.repo, path)
    return stored is not None and stored.get("blob_sha") == blob_sha and stored.get("origin") == run.origin(path)


async def delete_file(repo: str, path: str) -> int:
    return await asyncio.to_thread(vector_store.delete_by_file, repo, path)


async def _github_facts(repo: str) -> tuple[str | None, bool, str | None]:
    info = (await github.owner_repos(repo.split("/")[0])).get(repo.lower())
    if info is None:
        logger.info("%s is not in its owner's repo list; asking GitHub for it", repo)
        info = await github.repo_facts(repo)
    return info["description"], info["fork"], info.get("created_at")


async def _start(
    repo: str, sha: str, include_paths: list[str] | None, third_party_paths: list[str] | None, own_work: bool
) -> _Run:
    description, is_fork, created_at = await _github_facts(repo)
    return _Run(
        repo, sha, include_paths, third_party_paths, own_work, is_fork, description, False, IndexResult(), created_at
    )


async def _commit_date(run: _Run) -> str | None:
    if run.local:
        return None
    try:
        return (await github.commit(run.repo, run.sha))[1]
    except github.GitHubRateLimited:
        raise
    except Exception as e:
        logger.warning("no commit date for %s@%s: %s", run.repo, run.sha[:8], e)
        return None


async def _refresh_repo_card(run: _Run) -> None:
    payloads = await asyncio.to_thread(vector_store.repo_payloads, run.repo)
    if not any(p["path"] for p in payloads):
        await asyncio.to_thread(vector_store.delete_by_file, run.repo, "")
        return
    text = cards.repo_card_text(
        run.repo,
        payloads,
        run.description,
        run.is_fork,
        run.own_work,
        run.sha,
        await _commit_date(run),
        run.created_at,
    )
    stored = await asyncio.to_thread(vector_store.stored_file, run.repo, "")
    if stored and stored["text"] == text:
        return
    dense, sparse = await asyncio.to_thread(_embed, [text])
    payload = {
        "sha": run.sha,
        "blob_sha": "",
        "kind": "repo_card",
        "origin": "own",
        "start_line": 1,
        "end_line": 1,
        "text": text,
    }
    await asyncio.to_thread(vector_store.upsert, [_point(run.repo, "", 0, dense[0], sparse[0], payload)])


async def _delete_old(run: _Run, change: FileChange, gate: asyncio.Semaphore) -> bool:
    if change.status == "removed":
        old_path = change.path
    elif change.status == "renamed" and change.previous_path:
        old_path = change.previous_path
    else:
        return False
    async with gate:
        deleted = await delete_file(run.repo, old_path)
    run.result.chunks_deleted += deleted
    return deleted > 0


async def _apply_one(run: _Run, change: FileChange, gate: asyncio.Semaphore, touched: bool) -> None:
    async with gate:
        if change.status != "removed":
            touched |= await _index_changed(run, change)
        run.result.files_changed += touched


async def _index_changed(run: _Run, change: FileChange) -> bool:
    if not is_indexable(change.path, 1, run.include_paths):
        deleted = await delete_file(run.repo, change.path)
        run.result.chunks_deleted += deleted
        return deleted > 0
    if await _is_current(run, change.path, change.blob_sha):
        return False
    text = await github.fetch_text(run.repo, run.sha, change.path, MAX_FILE_BYTES)
    if text is not None and not is_indexable(change.path, len(text.encode()), run.include_paths):
        text = None
    await _write_file(run, change.path, change.blob_sha, text)
    return True


async def _apply(run: _Run, changes: list[FileChange]) -> None:
    gate = asyncio.Semaphore(FILE_CONCURRENCY)
    # Deletes finish first: a rename A->B next to a new file at A must not delete the new A.
    deleted = await asyncio.gather(*(_delete_old(run, c, gate) for c in changes))
    await asyncio.gather(*(_apply_one(run, c, gate, d) for c, d in zip(changes, deleted)))


async def apply_changes(
    repo: str,
    sha: str,
    changes: list[FileChange],
    include_paths: list[str] | None,
    third_party_paths: list[str] | None = None,
    own_work: bool = False,
) -> IndexResult:
    run = await _start(repo, sha, include_paths, third_party_paths, own_work)
    await _apply(run, changes)
    await _refresh_repo_card(run)
    return run.result


async def index_repo_full(
    repo: str,
    sha: str,
    include_paths: list[str] | None,
    third_party_paths: list[str] | None = None,
    own_work: bool = False,
) -> IndexResult:
    run = await _start(repo, sha, include_paths, third_party_paths, own_work)
    tree = await github.list_tree(repo, sha)
    wanted = [f for f in tree if is_indexable(f.path, f.size, include_paths)]
    run.result.chunks_deleted = await asyncio.to_thread(vector_store.delete_repo_except, repo, {f.path for f in wanted})
    await _apply(run, [FileChange("modified", f.path, None, f.blob_sha) for f in wanted])
    await _refresh_repo_card(run)
    logger.info("indexed %s@%s: %s", repo, sha[:8], run.result)
    return run.result


async def _local_run(
    repo: str, include_paths: list[str] | None, third_party_paths: list[str] | None, own_work: bool
) -> _Run:
    try:
        description, is_fork, created_at = await _github_facts(repo)
    except Exception as e:
        logger.warning("no GitHub facts for %s: %s", repo, e)
        description, is_fork, created_at = None, False, None
    return _Run(
        repo,
        LOCAL_SHA,
        include_paths,
        third_party_paths,
        own_work,
        is_fork,
        description,
        True,
        IndexResult(),
        created_at,
    )


async def index_local_full(
    repo: str,
    root: Path,
    include_paths: list[str] | None,
    third_party_paths: list[str] | None = None,
    own_work: bool = False,
) -> IndexResult:
    """Indexes files from a checkout on disk, so edits that are not pushed can be indexed.
    Links point at the default branch, not at a commit that may not be pushed."""
    found: dict[str, tuple[str, bytes]] = {}
    for prefix in include_paths or [""]:
        base = root / prefix
        if not base.exists():
            raise FileNotFoundError(f"{base} does not exist; refusing to delete {repo} from the index")
        for file in [base] if base.is_file() else sorted(base.rglob("*")):
            if not file.is_file():
                continue
            path = file.relative_to(root).as_posix()
            if not is_indexable(path, file.stat().st_size, include_paths):
                continue
            data = file.read_bytes()
            blob_sha = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
            found[path] = (blob_sha, data)
    run = await _local_run(repo, include_paths, third_party_paths, own_work)
    run.result.chunks_deleted = await asyncio.to_thread(vector_store.delete_repo_except, repo, set(found))
    for path, (blob_sha, data) in found.items():
        if await _is_current(run, path, blob_sha):
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        await _write_file(run, path, blob_sha, text)
        run.result.files_changed += 1
    await _refresh_repo_card(run)
    logger.info("indexed %s from disk: %s", repo, run.result)
    return run.result
