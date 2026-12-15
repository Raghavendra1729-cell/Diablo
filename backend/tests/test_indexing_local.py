import asyncio
import hashlib

import pytest
from qdrant_client import models

from src.config import settings
from src.indexing import github, indexer
from src.vectordb import vector_store
from tests import fakes

REPO = "me/demo"


@pytest.fixture(autouse=True)
def http_mock():
    """Replaces the conftest fixture that blocks all real HTTP, Qdrant is real here."""
    yield


@pytest.fixture
def facts(monkeypatch):
    return fakes.github_facts(monkeypatch)


@pytest.fixture
def root(tmp_path):
    (tmp_path / "backend/data").mkdir(parents=True)
    (tmp_path / "backend/data/resume.md").write_text("I built a search engine in Rust.\n")
    (tmp_path / "backend/data/notes.md").write_text("Notes about projects.\n")
    (tmp_path / "backend/src").mkdir()
    (tmp_path / "backend/src/app.py").write_text("print('hi')\n")
    (tmp_path / "README.md").write_text("readme\n")
    return tmp_path


def run(root, include=("backend/data/",)):
    return asyncio.run(indexer.index_local_full(REPO, root, list(include)))


def points():
    flt = models.Filter(must=[models.FieldCondition(key="repo", match=models.MatchValue(value=REPO))])
    found, _ = vector_store.get_client().scroll(settings.collection, scroll_filter=flt, limit=1000, with_payload=True)
    return [p.payload for p in found]


def paths():
    return sorted({p["path"] for p in points() if p["path"]})


def test_indexes_only_files_under_include_paths_with_relative_paths(embed, facts, root):
    result = run(root)
    assert paths() == ["backend/data/notes.md", "backend/data/resume.md"]
    assert result.files_changed == 2


def test_payload_has_blob_sha_and_points_at_the_default_branch(embed, facts, root):
    run(root)
    data = (root / "backend/data/resume.md").read_bytes()
    expected = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    payload = vector_store.stored_file(REPO, "backend/data/resume.md")
    assert payload["blob_sha"] == expected
    assert payload["sha"] == "HEAD"
    assert payload["kind"] == "profile"


def test_second_run_without_changes_writes_nothing(embed, facts, root):
    run(root)
    embedded = embed.texts_embedded
    result = run(root)
    assert embed.texts_embedded == embedded
    assert result.files_changed == 0


def test_edited_file_is_reindexed_alone(embed, facts, root):
    run(root)
    (root / "backend/data/notes.md").write_text("Notes, now changed.\n")
    result = run(root)
    assert result.files_changed == 1
    assert any("now changed" in p["text"] for p in points())


def test_deleted_file_loses_its_chunks(embed, facts, root):
    run(root)
    (root / "backend/data/notes.md").unlink()
    result = run(root)
    assert paths() == ["backend/data/resume.md"]
    assert result.chunks_deleted >= 1


def test_the_repo_card_uses_github_facts_when_they_can_be_had(embed, facts, root):
    facts["me/demo"] = {"description": "My portfolio brain.", "fork": False}
    run(root)
    text = vector_store.stored_file(REPO, "")["text"]
    assert "Description: My portfolio brain." in text and "Last commit" not in text


def test_the_repo_card_is_built_when_the_github_call_fails(embed, root, monkeypatch):
    async def offline(owner):
        raise OSError("no network")

    monkeypatch.setattr(github, "owner_repos", offline)
    run(root)
    text = vector_store.stored_file(REPO, "")["text"]
    assert text.startswith("Repository demo, one of his own projects.") and "Description" not in text


def test_a_missing_include_path_raises_before_anything_is_deleted(embed, facts, root):
    asyncio.run(indexer.index_local_full(REPO, root, ["backend/data/"]))
    with pytest.raises(FileNotFoundError):
        asyncio.run(indexer.index_local_full(REPO, root, ["backend/dta/"]))
    assert paths() == ["backend/data/notes.md", "backend/data/resume.md"]


def test_a_file_that_is_not_utf8_is_not_indexed(embed, facts, root):
    (root / "backend/data/broken.md").write_bytes(b"\xff\xfe not text")
    asyncio.run(indexer.index_local_full(REPO, root, ["backend/data/"]))
    assert "backend/data/broken.md" not in paths()


def test_a_file_over_the_size_cap_is_not_indexed(embed, facts, root):
    (root / "backend/data/huge.md").write_text("x" * (200 * 1024 + 1))
    run(root)
    assert "backend/data/huge.md" not in paths()


def test_only_prose_under_the_knowledge_directory_is_profile():
    from src.indexing.indexer import kind_of

    assert kind_of("backend/data/highlights.md") == "profile"
    assert kind_of("resume.md") == "doc"
    assert kind_of("docs/resume.md") == "doc"
    assert kind_of("backend/data/notes.py") == "file_card"
