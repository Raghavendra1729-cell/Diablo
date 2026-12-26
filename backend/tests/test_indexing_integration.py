"""Run against a real Qdrant (QDRANT_URL) with a throwaway collection."""

import asyncio

import pytest
from qdrant_client import models

from src.config import settings
from src.embeddings import embedder
from src.indexing import github, indexer
from src.indexing.github import FileChange, TreeFile
from src.retrieval import retriever
from src.vectordb import vector_store
from tests import fakes

pytestmark = pytest.mark.integration

REPO = "me/demo"
OTHER = "me/other"


@pytest.fixture(autouse=True)
def http_mock():
    """Replaces the conftest fixture that blocks all real HTTP, Qdrant is real here."""
    yield


@pytest.fixture
def files(monkeypatch):
    """Fake GitHub: path -> text. Counts fetches."""
    content: dict[str, str] = {}
    fetched: list[str] = []

    async def fetch_text(repo, sha, path, max_bytes=None):
        fetched.append(path)
        return content[path]

    monkeypatch.setattr(github, "fetch_text", fetch_text)
    content["fetched"] = fetched
    return content


@pytest.fixture(autouse=True)
def facts(monkeypatch):
    return fakes.github_facts(monkeypatch)


def stored(repo=REPO):
    flt = models.Filter(must=[models.FieldCondition(key="repo", match=models.MatchValue(value=repo))])
    points, _ = vector_store.get_client().scroll(settings.collection, scroll_filter=flt, limit=1000, with_payload=True)
    return [p.payload for p in points]


def paths(repo=REPO):
    """(path, chunk) of the file points; the repo card is looked at on its own."""
    return sorted((p["path"], p["chunk_index"]) for p in stored(repo) if p["path"])


def card_of(repo=REPO):
    return vector_store.stored_file(repo, "")


def point_ids():
    points, _ = vector_store.get_client().scroll(settings.collection, limit=1000)
    return sorted(str(p.id) for p in points)


def change(path, blob="b1", status="added", previous=None):
    return FileChange(status, path, previous, blob)


def big_text(label, rows):
    return "\n".join(f"{label} line {i} " + "word " * 12 for i in range(rows))


def apply(changes, sha="sha1", include=None, repo=REPO, **rules):
    return asyncio.run(indexer.apply_changes(repo, sha, changes, include, **rules))


def test_modified_prose_file_with_fewer_chunks_leaves_no_stale_chunks(embed, files):
    files["a.md"] = big_text("alpha", 80)
    apply([change("a.md", "b1")])
    before = len(paths())
    assert before > 3

    files["a.md"] = "# Short\nonly this\n"
    result = apply([change("a.md", "b2", "modified")], sha="sha2")
    assert paths() == [("a.md", 0)]
    assert result.chunks_deleted == before - 1 and result.chunks_upserted == 1


def test_the_old_tail_of_a_modified_file_goes_before_the_new_points_are_written(embed, files, monkeypatch):
    files["a.md"] = big_text("alpha", 80)
    apply([change("a.md", "b1")])
    events = []
    real_upsert, real_tail = vector_store.upsert, vector_store.delete_file_tail
    monkeypatch.setattr(vector_store, "upsert", lambda pts: events.append("upsert") or real_upsert(pts))
    monkeypatch.setattr(vector_store, "delete_file_tail", lambda *a: events.append("tail") or real_tail(*a))
    monkeypatch.setattr(vector_store, "delete_by_file", lambda *a: events.append("delete all"))
    files["a.md"] = big_text("beta", 80)
    apply([change("a.md", "b2", "modified")], sha="sha2")
    assert events[:2] == ["tail", "upsert"] and "delete all" not in events


def test_chunk_zero_is_written_last_so_a_half_written_file_is_redone(embed, files, monkeypatch):
    sent = []
    real_upsert = vector_store.upsert
    monkeypatch.setattr(vector_store, "upsert", lambda pts: sent.append(pts) or real_upsert(pts))
    files["a.md"] = big_text("alpha", 80)
    apply([change("a.md", "b1")])
    file_points = next(pts for pts in sent if pts[0].payload["path"] == "a.md")
    assert [p.payload["chunk_index"] for p in file_points][-1] == 0 and len(file_points) > 3


def test_removed_file_points_are_gone(embed, files):
    files["a.py"] = big_text("alpha", 30)
    files["b.py"] = "print('keep me')\n"
    apply([change("a.py"), change("b.py")])
    result = apply([change("a.py", "b1", "removed")])
    assert [p for p, _ in paths()] == ["b.py"]
    assert result.chunks_deleted == 1 and result.files_changed == 1


def test_renamed_file_moves_to_the_new_path(embed, files):
    files["old.py"] = big_text("moved", 30)
    apply([change("old.py", "b1")])
    files["new.py"] = files["old.py"]
    result = apply([change("new.py", "b1", "renamed", previous="old.py")])
    assert {p for p, _ in paths()} == {"new.py"}
    assert result.files_changed == 1


def test_same_changes_twice_give_the_same_points(embed, files):
    files["a.py"] = big_text("alpha", 60)
    files["README.md"] = "# Title\n\nSome words.\n"
    apply([change("a.py", "b1"), change("README.md", "b2")])
    first = (point_ids(), len(paths()))
    apply([change("a.py", "other-blob"), change("README.md", "other-blob2")])
    assert (point_ids(), len(paths())) == first


def test_index_repo_full_removes_files_missing_from_the_new_tree_and_keeps_the_repo_card(embed, files, monkeypatch):
    files["keep.py"] = "x = 1\n"
    files["drop.py"] = "y = 2\n"
    files["other.py"] = "z = 3\n"

    async def tree_v1(repo, sha):
        return [TreeFile("keep.py", 6, "k1"), TreeFile("drop.py", 6, "d1")]

    async def tree_v2(repo, sha):
        return [TreeFile("keep.py", 6, "k1"), TreeFile("logo.png", 50, "p1")]

    monkeypatch.setattr(github, "list_tree", tree_v1)
    asyncio.run(indexer.index_repo_full(REPO, "s1", None))
    asyncio.run(indexer.apply_changes(OTHER, "s1", [change("other.py")], None))
    assert {p for p, _ in paths()} == {"keep.py", "drop.py"}
    assert "drop.py" in card_of()["text"]

    monkeypatch.setattr(github, "list_tree", tree_v2)
    result = asyncio.run(indexer.index_repo_full(REPO, "s2", None))
    assert {p for p, _ in paths()} == {"keep.py"}
    assert result.chunks_deleted == 1
    assert "drop.py" not in card_of()["text"] and "keep.py" in card_of()["text"]
    assert {p for p, _ in paths(OTHER)} == {"other.py"}


def test_delete_repo_except_never_deletes_the_repo_card(embed, files):
    files["a.py"] = "x = 1\n"
    apply([change("a.py")])
    assert vector_store.delete_repo_except(REPO, set()) == 1
    assert card_of() is not None


def test_the_repo_card_goes_when_the_repo_has_no_files_left(embed, files):
    files["a.py"] = "x = 1\n"
    apply([change("a.py")])
    assert card_of() is not None
    apply([change("a.py", "b1", "removed")])
    assert stored() == []


def test_unchanged_blob_is_not_fetched_or_written_again(embed, files):
    files["a.py"] = big_text("alpha", 30)
    apply([change("a.py", "b1")])
    embedded, fetches = embed.texts_embedded, len(files["fetched"])
    assert embedded == 2

    result = apply([change("a.py", "b1", "modified")], sha="sha1")
    assert embed.texts_embedded == embedded
    assert len(files["fetched"]) == fetches
    assert result.files_changed == 0

    apply([change("a.py", "b-new", "modified")], sha="sha1")
    assert embed.texts_embedded == embedded + 1


def test_secret_and_empty_files_are_deleted_not_indexed(embed, files, caplog):
    files["a.py"] = "x = 1\n"
    apply([change("a.py", "b1")])
    files["a.py"] = "KEY = 'AKIAABCDEFGHIJKLMNOP'\n"
    with caplog.at_level("INFO"):
        apply([change("a.py", "b2", "modified")])
    assert paths() == []
    assert f"skipped {REPO}/a.py: matches the secrets filter" in caplog.text
    files["a.py"] = "   \n"
    apply([change("a.py", "b3", "modified")])
    assert paths() == []


def test_secret_files_are_counted(embed, files):
    from prometheus_client import REGISTRY

    before = REGISTRY.get_sample_value("diablo_index_secret_skips_total") or 0
    files["a.py"] = "KEY = 'AKIAABCDEFGHIJKLMNOP'\n"
    apply([change("a.py", "b1")])
    assert REGISTRY.get_sample_value("diablo_index_secret_skips_total") == before + 1


def test_prose_payload_has_the_documented_fields(embed, files):
    files["resume.md"] = "# Resume\nSkills: python\n"
    apply([change("resume.md", "bb")], sha="c" * 40)
    assert vector_store.stored_file(REPO, "resume.md") == {
        "repo": REPO,
        "path": "resume.md",
        "sha": "c" * 40,
        "blob_sha": "bb",
        "chunk_index": 0,
        "start_line": 1,
        "end_line": 2,
        "kind": "doc",
        "origin": "own",
        "text": "# Resume\nSkills: python",
    }


def test_prose_is_embedded_with_repo_and_path_in_front_but_stored_plain(embed, files, monkeypatch):
    seen = []
    real = indexer._embed
    monkeypatch.setattr(indexer, "_embed", lambda texts: seen.append(texts) or real(texts))
    files["docs/guide.md"] = "# Guide\nSetup steps\n"
    apply([change("docs/guide.md", "b1")])
    assert seen[0] == ["demo docs/guide.md\n# Guide\nSetup steps"]
    assert vector_store.stored_file(REPO, "docs/guide.md")["text"] == "# Guide\nSetup steps"


def test_code_and_text_files_get_one_file_card_and_the_body_is_kept_apart_from_what_is_searched(embed, files):
    files["server/socket.js"] = (
        "const secret_body = 1;\nexport function initSocket(io) {}\nfunction handleMessage() {}\n"
    )
    files["notes.txt"] = "a plain text note\nsecond line\n"
    files["package.json"] = '{"dependencies": {"express": "1"}}'
    apply([change("server/socket.js"), change("notes.txt"), change("package.json")])
    assert paths() == [("notes.txt", 0), ("package.json", 0), ("server/socket.js", 0)]
    card = vector_store.stored_file(REPO, "server/socket.js")
    assert card.pop("source") == files["server/socket.js"]
    assert card == {
        "repo": REPO,
        "path": "server/socket.js",
        "sha": "sha1",
        "blob_sha": "b1",
        "chunk_index": 0,
        "start_line": 1,
        "end_line": 3,
        "kind": "file_card",
        "origin": "own",
        "text": "File server/socket.js in the demo repository. JavaScript, 3 lines. Defines: initSocket, handleMessage.",
        "language": "JavaScript",
        "lines": 3,
        "size": len(files["server/socket.js"].encode()),
        "symbols": [{"name": "initSocket", "line": 2}, {"name": "handleMessage", "line": 3}],
    }
    assert "secret_body" not in str(vector_store.search_sparse(embed.embed_query_sparse("socket"), 10))
    assert vector_store.stored_file(REPO, "notes.txt")["kind"] == "file_card"
    assert vector_store.stored_file(REPO, "package.json")["dependencies"] == ["express"]


def test_repo_card_is_rebuilt_from_the_stored_points_and_github_facts(embed, files, facts):
    facts["me/demo"] = {"description": "A demo app.", "fork": False, "created_at": "2025-09-23T08:00:00Z"}
    files["README.md"] = "# Demo\n"
    files["src/app.py"] = "def run():\n    pass\n"
    apply([change("README.md"), change("src/app.py")], sha="cdce5720ef")
    card = card_of()
    assert card["kind"] == "repo_card" and card["origin"] == "own" and card["path"] == ""
    assert card["text"].splitlines() == [
        "Repository demo, one of his own projects. https://github.com/me/demo",
        "Description: A demo app.",
        "Languages: Python 100%.",
        "Top level of the indexed files: src/, README.md",
        "Notable files: README.md, src/app.py",
        "Repository created on GitHub on 2025-09-23. Last commit 2026-03-21 (cdce572).",
    ]
    files["src/more.py"] = "x = 1\n"
    apply([change("src/more.py")], sha="cdce5720ef")
    assert "files." not in card_of()["text"]


def test_a_failed_github_commit_lookup_only_leaves_the_date_out(embed, files, monkeypatch):
    async def boom(repo, ref):
        raise RuntimeError("github down")

    monkeypatch.setattr(github, "commit", boom)
    files["a.py"] = "x = 1\n"
    apply([change("a.py")])
    assert "Last commit" not in card_of()["text"]


def test_a_fork_is_third_party_but_its_card_is_own(embed, files, facts):
    facts["me/demo"] = {"description": None, "fork": True}
    files["a.py"] = "x = 1\n"
    apply([change("a.py")])
    assert vector_store.stored_file(REPO, "a.py")["origin"] == "third_party"
    assert card_of()["origin"] == "own"
    assert "a fork of someone else's repository" in card_of()["text"]


def test_own_work_forks_and_third_party_paths(embed, files, facts):
    facts["me/demo"] = {"description": None, "fork": True}
    files["a.py"] = "x = 1\n"
    files["clone/page.html"] = "<p>hi</p>\n"
    apply([change("a.py"), change("clone/page.html")], third_party_paths=["clone/"], own_work=True)
    assert vector_store.stored_file(REPO, "a.py")["origin"] == "own"
    assert vector_store.stored_file(REPO, "clone/page.html")["origin"] == "third_party"


def test_a_changed_origin_reindexes_a_file_whose_blob_did_not_change(embed, files):
    files["prompts.md"] = "# Prompt\nYou are someone else.\n"
    apply([change("prompts.md", "b1")])
    assert vector_store.stored_file(REPO, "prompts.md")["origin"] == "own"
    result = apply([change("prompts.md", "b1", "modified")], third_party_paths=["prompts.md"])
    assert vector_store.stored_file(REPO, "prompts.md")["origin"] == "third_party"
    assert result.files_changed == 1


def test_a_rate_limited_github_facts_call_fails_the_run(embed, files, monkeypatch):
    async def limited(owner):
        raise github.GitHubRateLimited(1900000000)

    monkeypatch.setattr(github, "owner_repos", limited)
    files["a.py"] = "x = 1\n"
    with pytest.raises(github.GitHubRateLimited):
        apply([change("a.py")])
    assert stored() == []


def test_modified_file_that_became_non_indexable_loses_its_points(embed, files):
    files["a.py"] = "x = 1\n"
    apply([change("a.py", "b1")], include=None)
    apply([change("a.py", "b2", "modified")], include=["docs/"])
    assert paths() == []


def test_ensure_collection_is_idempotent_and_keeps_data(embed, files):
    files["a.py"] = "x = 1\n"
    apply([change("a.py")])
    vector_store.ensure_collection(dense_dim=fakes.DIM)
    assert vector_store.count() == 2
    assert vector_store.repo_names() == [REPO]


@pytest.fixture
def corpus(embed, files, facts):
    facts["me/forked"] = {"description": None, "fork": True}
    files["server.py"] = "def worker_pool():\n    # threadpool executor limits concurrent requests\n    return 10\n"
    files["cooking.md"] = "# Recipes\npasta tomato basil garlic olive oil dinner\n"
    files["resume.md"] = "# Resume\neducation: computer science degree, skills: python cpp\n"
    apply([change("server.py", "s"), change("cooking.md", "c"), change("resume.md", "r")])
    apply([change("server.py", "s")], repo=OTHER)
    files["zebra.py"] = "def zebra_crossing():\n    return 1\n"
    apply([change("zebra.py", "z")], repo="me/forked")


@pytest.mark.parametrize("strategy", ["dense", "sparse", "hybrid"])
def test_every_strategy_finds_the_right_file(corpus, strategy):
    chunks = retriever.retrieve("worker pool concurrent requests", top_k=2, strategy=strategy)
    assert chunks[0].path == "server.py"
    assert chunks[0].kind == "file_card" and chunks[0].origin == "own"
    assert chunks[0].rank == 1 and chunks[0].start_line == 1 and chunks[0].end_line == 3


def test_explicit_repo_restricts_the_search(corpus):
    chunks = retriever.retrieve("worker pool", repo=OTHER)
    assert chunks and {c.repo for c in chunks} == {OTHER}


def test_third_party_points_are_found_only_when_the_query_names_the_repo(corpus):
    unnamed = retriever.retrieve("zebra crossing", top_k=20)
    assert "zebra.py" not in {c.path for c in unnamed}
    assert "me/forked" in {c.repo for c in unnamed}
    named = retriever.retrieve("zebra crossing in the forked repo", top_k=20)
    assert next(c for c in named if c.path == "zebra.py").origin == "third_party"


def test_a_fork_stays_discoverable_through_its_repo_card(corpus):
    cards_found = [
        c for c in retriever.retrieve("a fork of someone else's repository", top_k=10) if c.kind == "repo_card"
    ]
    assert cards_found[0].repo == "me/forked"


def test_real_bge_model_gives_sensible_neighbours(store, monkeypatch):
    from fastembed import TextEmbedding

    try:
        model = TextEmbedding(settings.embed_model, local_files_only=True)
    except Exception:
        pytest.skip("bge-small is not cached")
    vector_store.get_client().delete_collection(settings.collection)
    vector_store.ensure_collection()
    texts = {
        "net.py": "def open_socket(): create a TCP socket and listen for connections",
        "food.md": "A recipe for tomato pasta with fresh basil",
    }
    dense = {k: list(model.embed([v]))[0].tolist() for k, v in texts.items()}
    sparse = embedder.embed_texts_sparse(list(texts.values()))
    points = [
        models.PointStruct(
            id=vector_store.chunk_id(REPO, path, 0),
            vector={"dense": dense[path], "sparse": models.SparseVector(**sp)},
            payload={
                "repo": REPO,
                "path": path,
                "sha": "s",
                "blob_sha": "b",
                "chunk_index": 0,
                "start_line": 1,
                "end_line": 1,
                "kind": "file_card",
                "origin": "own",
                "text": texts[path],
            },
        )
        for path, sp in zip(texts, sparse)
    ]
    vector_store.upsert(points)
    monkeypatch.setattr(embedder, "embed_query", lambda q: list(model.embed([q]))[0].tolist())
    chunks = retriever.retrieve("how do I listen on a network port", strategy="dense")
    assert chunks[0].path == "net.py"


def test_a_crash_after_writing_but_before_the_tail_is_deleted_is_redone(embed, files, monkeypatch):
    files["a.md"] = big_text("alpha", 80)
    apply([change("a.md", "b1")])
    files["a.md"] = "# Short\nonly this\n"
    real_tail = vector_store.delete_file_tail

    def crash(*args):
        raise RuntimeError("worker died")

    monkeypatch.setattr(vector_store, "delete_file_tail", crash)
    with pytest.raises(RuntimeError):
        apply([change("a.md", "b2", "modified")], sha="sha2")
    monkeypatch.setattr(vector_store, "delete_file_tail", real_tail)
    apply([change("a.md", "b2", "modified")], sha="sha2")
    assert paths() == [("a.md", 0)]


def test_deletes_of_removed_and_renamed_paths_finish_before_any_write(embed, files, monkeypatch):
    import time

    files["a.py"] = "a = 1\n"
    files["z.py"] = "z = 1\n"
    apply([change("a.py", "b1"), change("z.py", "b9")])
    files["b.py"] = "b = 1\n"
    files["a.py"] = "a = 2\n"
    events = []
    real_delete, real_upsert = vector_store.delete_by_file, vector_store.upsert

    def slow_delete(repo, path):
        time.sleep(0.2)
        events.append("delete")
        return real_delete(repo, path)

    monkeypatch.setattr(vector_store, "delete_by_file", slow_delete)
    monkeypatch.setattr(vector_store, "upsert", lambda pts: events.append("upsert") or real_upsert(pts))
    apply(
        [change("z.py", "b9", "removed"), change("b.py", "b1", "renamed", previous="a.py"), change("a.py", "b2")],
        sha="sha2",
    )
    assert events.index("upsert") > max(i for i, e in enumerate(events) if e == "delete")
    assert {p for p, _ in paths()} == {"a.py", "b.py"}


def test_the_repo_card_languages_count_only_own_files(embed, files, facts):
    facts["me/demo"] = {"description": None, "fork": False}
    files["mine.py"] = "x = 1\n"
    files["clone/page.js"] = "var y = 2;\n"
    apply([change("mine.py"), change("clone/page.js")], third_party_paths=["clone/"])
    text = card_of()["text"]
    assert "JavaScript" not in text and "Python 100%" in text


def test_a_repo_missing_from_the_owner_list_gets_its_fork_flag_from_one_call(embed, files, monkeypatch, caplog):
    calls = []

    async def repo_facts(repo):
        calls.append(repo)
        return {"description": "d", "fork": True, "pushed_at": None}

    monkeypatch.setattr(github, "repo_facts", repo_facts)
    files["a.py"] = "x = 1\n"
    with caplog.at_level("INFO"):
        apply([change("a.py")])
    assert calls == [REPO]
    assert vector_store.stored_file(REPO, "a.py")["origin"] == "third_party"
    assert any("not in its owner's repo list" in r.message for r in caplog.records)


def test_a_push_replaces_the_kept_text_and_a_delete_or_a_new_secret_removes_it(embed, files):
    files["a.py"], files["b.py"] = "x = 1\n", "y = 1\n"
    apply([change("a.py"), change("b.py")])
    files["a.py"] = "x = 2\n"
    apply([change("a.py", blob="b2")], sha="sha2")
    assert vector_store.stored_source(REPO, "a.py", "sha2") == "x = 2\n"
    assert vector_store.stored_source(REPO, "a.py", "sha1") is None
    vector_store.keep_source(REPO, "a.py", "sha1", "a late write for the old commit")
    assert vector_store.stored_source(REPO, "a.py", "sha2") == "x = 2\n"
    files["b.py"] = "KEY = 'AKIAABCDEFGHIJKLMNOP'\n"
    apply([FileChange("removed", "a.py", None, ""), change("b.py", blob="b3")], sha="sha3")
    assert vector_store.stored_file(REPO, "a.py") is None and vector_store.stored_file(REPO, "b.py") is None
