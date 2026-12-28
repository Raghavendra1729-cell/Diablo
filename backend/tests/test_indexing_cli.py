import asyncio
from pathlib import Path

import pytest
import yaml

from src.indexing import cli, github
from src.indexing.indexer import IndexResult


def test_index_corpus_indexes_each_repo_at_its_pinned_sha(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus.yaml"
    corpus.write_text(
        yaml.safe_dump(
            {
                "repos": [
                    {"repo": "a/one", "sha": "s1"},
                    {"repo": "a/two", "sha": "s2", "include_paths": ["backend/data/"]},
                ]
            }
        )
    )
    seen = []

    async def fake_index(repo, sha, include, third_party, own_work):
        seen.append((repo, sha, include, third_party, own_work))
        return IndexResult()

    monkeypatch.setattr(cli, "index_repo_full", fake_index)
    asyncio.run(cli.index_corpus(str(corpus)))
    assert seen == [("a/one", "s1", None, None, False), ("a/two", "s2", ["backend/data/"], None, False)]


def test_index_corpus_passes_provenance_through(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus.yaml"
    corpus.write_text(
        yaml.safe_dump(
            {
                "repos": [
                    {"repo": "a/one", "sha": "s1", "third_party_paths": ["clone/"]},
                    {"repo": "a/two", "sha": "s2", "own_work": True},
                    {"repo": "a/me", "local": True, "third_party_paths": ["x/"], "own_work": True},
                ]
            }
        )
    )
    seen = []

    async def fake_index(repo, sha, include, third_party, own_work):
        seen.append((repo, third_party, own_work))
        return IndexResult()

    async def fake_local(repo, root, include, third_party, own_work):
        seen.append((repo, third_party, own_work))
        return IndexResult()

    monkeypatch.setattr(cli, "index_repo_full", fake_index)
    monkeypatch.setattr(cli, "index_local_full", fake_local)
    asyncio.run(cli.index_corpus(str(corpus)))
    assert seen == [("a/one", ["clone/"], False), ("a/two", None, True), ("a/me", ["x/"], True)]


def test_index_repo_without_sha_uses_the_head_commit(monkeypatch):
    async def commit(repo, ref):
        return f"{ref}-of-{repo}", "2026-03-21T10:00:00Z"

    seen = []

    async def fake_index(repo, sha, include, third_party, own_work):
        seen.append((repo, sha))
        return IndexResult()

    monkeypatch.setattr(github, "commit", commit)
    monkeypatch.setattr(cli, "index_repo_full", fake_index)
    asyncio.run(cli.index_repo("a/one", None, None))
    asyncio.run(cli.index_repo("a/one", "pinned", None))
    assert seen == [("a/one", "HEAD-of-a/one"), ("a/one", "pinned")]


def test_index_corpus_sends_local_entries_to_the_disk_indexer(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus.yaml"
    corpus.write_text(
        yaml.safe_dump(
            {
                "repos": [
                    {"repo": "a/one", "sha": "s1"},
                    {"repo": "a/me", "local": True, "include_paths": ["backend/data/"]},
                ]
            }
        )
    )
    github_calls, local_calls = [], []

    async def fake_github(repo, sha, include, third_party, own_work):
        github_calls.append((repo, sha))
        return IndexResult()

    async def fake_local(repo, root, include, third_party, own_work):
        local_calls.append((repo, root, include))
        return IndexResult()

    monkeypatch.setattr(cli, "index_repo_full", fake_github)
    monkeypatch.setattr(cli, "index_local_full", fake_local)
    asyncio.run(cli.index_corpus(str(corpus)))
    assert github_calls == [("a/one", "s1")]
    assert local_calls == [("a/me", cli.REPO_ROOT, ["backend/data/"])]
    assert (cli.REPO_ROOT / "backend").is_dir()


def _repos_yaml(tmp_path, monkeypatch, entries):
    path = tmp_path / "repos.yaml"
    path.write_text(yaml.safe_dump({"repos": entries}))
    monkeypatch.setattr(cli, "REPOS_YAML", path)


@pytest.mark.integration
def test_index_repo_writes_the_repos_row_the_status_page_reads(pg, tmp_path, monkeypatch):
    _repos_yaml(tmp_path, monkeypatch, [{"repo": "a/one", "own_work": True}])
    seen = []

    async def fake_index(repo, sha, include, third_party, own_work):
        seen.append((repo, sha, own_work))
        return IndexResult()

    monkeypatch.setattr(cli, "index_repo_full", fake_index)
    asyncio.run(cli.index_and_record("a/one", "s1", None))
    asyncio.run(cli.index_and_record("a/one", "s2", None))

    assert seen == [("a/one", "s1", True), ("a/one", "s2", True)]
    rows = pg.query("select full_name, indexed_sha, status, own_work, indexed_at from repos")
    assert [(r["full_name"], r["indexed_sha"], r["status"], r["own_work"]) for r in rows] == [
        ("a/one", "s2", "ok", True)
    ]
    assert rows[0]["indexed_at"] is not None
    assert pg.query("select count(*) as n from index_jobs")[0]["n"] == 0


@pytest.mark.integration
def test_record_indexed_adds_rows_only_for_indexed_repos_without_one(pg, tmp_path, monkeypatch):
    _repos_yaml(tmp_path, monkeypatch, [{"repo": "a/known"}, {"repo": "a/new"}, {"repo": "a/not-indexed"}])
    monkeypatch.setattr(cli, "index_repo_full", lambda *a: asyncio.sleep(0, IndexResult()))
    asyncio.run(cli.index_and_record("a/known", "old", None))
    cards = {"a/known": {"sha": "newer"}, "a/new": {"sha": "s9"}}
    monkeypatch.setattr(cli.vector_store, "stored_file", lambda repo, path: cards.get(repo))

    assert asyncio.run(cli.record_indexed()) == ["a/new"]
    rows = pg.query("select full_name, indexed_sha, status from repos order by full_name")
    assert [(r["full_name"], r["indexed_sha"], r["status"]) for r in rows] == [
        ("a/known", "old", "ok"),
        ("a/new", "s9", "ok"),
    ]
    assert pg.query("select count(*) as n from index_jobs")[0]["n"] == 0


def test_the_image_holds_every_file_that_index_corpus_reads_from_disk():
    """In the image a missing one stops the command with "refusing to delete ... from the index"."""
    repo = Path(cli.__file__).parents[3]
    corpus = yaml.safe_load((repo / "backend/eval/corpus.yaml").read_text())
    [local] = [entry for entry in corpus["repos"] if entry.get("local")]
    outside_backend = [path for path in local["include_paths"] if not path.startswith("backend/")]
    assert outside_backend
    for path in outside_backend:
        assert f" {path} /home/user/app/{path}\n" in (repo / "Dockerfile").read_text()
