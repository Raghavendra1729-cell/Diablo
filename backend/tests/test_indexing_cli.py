import asyncio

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
