from types import SimpleNamespace

import pytest
from qdrant_client import models

from src.retrieval import retriever
from src.vectordb import vector_store
from tests import fakes

NAMES = ["me/Multithreaded-Http-Server", "me/Portfolio", "me/Diablo", "me/Portfolio-Old"]


def point(repo="me/Diablo", path="a.py", score=0.5, kind="file_card", text="t", origin="own"):
    return models.ScoredPoint(
        id=f"{repo}|{path}",
        version=0,
        score=score,
        payload={
            "repo": repo,
            "path": path,
            "sha": "c" * 40,
            "start_line": 3,
            "end_line": 9,
            "kind": kind,
            "origin": origin,
            "text": text,
        },
    )


@pytest.fixture
def store(monkeypatch):
    """Records every search and answers with whatever the test put in `answers`."""
    monkeypatch.setattr(retriever, "_repo_names_cache", None)
    monkeypatch.setattr(vector_store, "repo_names", lambda: NAMES)
    fakes.install(monkeypatch)
    calls = []
    answers = {"points": [point()], "when_filtered": None}

    def answer(kind):
        def fn(*args):
            flt = args[-1]
            calls.append((kind, flt))
            if flt is not None and answers["when_filtered"] is not None:
                return answers["when_filtered"]
            return answers["points"]

        return fn

    monkeypatch.setattr(vector_store, "search_dense", lambda v, limit, flt=None: answer("dense")(v, limit, flt))
    monkeypatch.setattr(vector_store, "search_sparse", lambda v, limit, flt=None: answer("sparse")(v, limit, flt))
    return SimpleNamespace(calls=calls, answers=answers)


def conditions(flt):
    """(origin == own, repos allowed besides, single repo) of a filter made by make_filter."""
    provenance = flt.must[0].should
    also = [c.match.any for c in provenance if c.key == "repo"]
    single = [c.match.value for c in flt.must[1:]]
    return provenance[0].match.value, also[0] if also else [], single[0] if single else None


def chunk(kind="code", origin="own", path="src/a.py"):
    return retriever.RetrievedChunk("me/Diablo", path, "f" * 40, 3, 9, kind, "body", 0.5, 1, origin)


def test_chunk_url_for_a_line_range_and_for_a_repo_card():
    assert chunk().url == f"https://github.com/me/Diablo/blob/{'f' * 40}/src/a.py#L3-L9"
    assert chunk("repo_card", path="").url == "https://github.com/me/Diablo"
    head = retriever.RetrievedChunk("me/Diablo", "a.py", "HEAD", 1, 2, "file_card", "t", 0.5, 1)
    assert head.url == "https://github.com/me/Diablo/blob/HEAD/a.py#L1-L2"


def test_a_link_to_markdown_opens_at_the_lines_and_a_link_with_a_space_stays_whole():
    base = f"https://github.com/me/Diablo/blob/{'f' * 40}"
    assert chunk(path="docs/README.md").url == f"{base}/docs/README.md?plain=1#L3-L9"
    assert chunk(path="my app/a.js").url == f"{base}/my%20app/a.js#L3-L9"


@pytest.mark.parametrize(
    "kind,label",
    [
        ("profile", "His own notes about himself, the authority on facts about him"),
        ("repo_card", "Repo card: Diablo"),
        ("file_card", "File card: Diablo/src/a.py"),
        ("code", "Code: Diablo/src/a.py lines 3-9"),
        ("doc", "Doc: Diablo/src/a.py lines 3-9"),
    ],
)
def test_context_label_for_each_kind(kind, label):
    assert chunk(kind).as_context() == f"[{label}]\nbody"


def test_third_party_text_is_labelled_as_written_by_other_people():
    text = chunk("doc", "third_party").as_context()
    assert text.startswith("[Doc: Diablo/src/a.py lines 3-9, text written by or about other people, not about him]\n")


def test_origin_comes_from_the_payload_and_defaults_to_own(store):
    store.answers["points"] = [point(origin="third_party")]
    assert retriever.retrieve("q")[0].origin == "third_party"


def test_retrieve_builds_ranked_chunks(store):
    store.answers["points"] = [point(path="a.py", score=0.9), point(path="b.py", score=0.4)]
    chunks = retriever.retrieve("how does it work", strategy="dense")
    assert [(c.path, c.rank, c.score) for c in chunks] == [("a.py", 1, 0.9), ("b.py", 2, 0.4)]


@pytest.mark.parametrize("strategy", ["dense", "sparse", "hybrid"])
def test_each_strategy_uses_its_own_search(store, strategy):
    retriever.retrieve("anything", strategy=strategy)
    expected = ["dense", "sparse"] if strategy == "hybrid" else [strategy]
    assert [kind for kind, _ in store.calls] == expected


def test_unknown_strategy_is_rejected(store):
    with pytest.raises(ValueError):
        retriever.retrieve("q", strategy="magic")


def test_retrieval_always_keeps_third_party_text_out_unless_the_repo_is_named(store):
    retriever.retrieve("what are his projects and his education")
    assert [conditions(flt) for _, flt in store.calls] == [("own", [], None)] * 2


def test_a_repo_named_in_the_query_is_let_through(store):
    retriever.retrieve("tell me about Diablo")
    assert conditions(store.calls[0][1]) == ("own", ["me/Diablo"], None)


def test_explicit_repo_restricts_the_search_and_is_let_through(store):
    retriever.retrieve("what is his education?", repo="me/Diablo")
    assert conditions(store.calls[0][1]) == ("own", ["me/Diablo"], "me/Diablo")


def test_search_for_answer_takes_one_query_and_uses_the_configured_top_k(store, monkeypatch):
    seen = []
    monkeypatch.setattr(retriever, "retrieve", lambda q, **kw: seen.append((q, kw)) or [])
    retriever.search_for_answer("what did he build with the queue")
    assert seen == [("what did he build with the queue", {"top_k": retriever.settings.top_k})]


def test_search_for_answer_applies_the_provenance_filter(store):
    retriever.search_for_answer("what did he build in Diablo")
    assert conditions(store.calls[0][1]) == ("own", ["me/Diablo"], None)


def test_search_for_answer_returns_at_most_top_k(store, monkeypatch):
    monkeypatch.setattr(retriever.settings, "top_k", 2)
    store.answers["points"] = [point(path=f"{i}.py") for i in range(6)]
    assert len(retriever.search_for_answer("anything")) == 2


def test_repo_names_are_cached_for_a_minute(store, monkeypatch):
    loads = []
    monkeypatch.setattr(vector_store, "repo_names", lambda: loads.append(1) or NAMES)
    retriever.repo_names()
    retriever.repo_names()
    assert len(loads) == 1
    t = retriever._repo_names_cache[0]
    monkeypatch.setattr(retriever, "_repo_names_cache", (t - 61, NAMES))
    retriever.repo_names()
    assert len(loads) == 2


def test_resolve_repo_accepts_short_or_full_names(store):
    assert retriever.resolve_repo("diablo") == "me/Diablo"
    assert retriever.resolve_repo("ME/PORTFOLIO") == "me/Portfolio"
    assert retriever.resolve_repo("nothing") is None


def test_qdrant_errors_are_raised(store, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(vector_store, "search_dense", boom)
    with pytest.raises(RuntimeError):
        retriever.retrieve("hello")


def test_rrf_fuse_is_stable_and_rewards_agreement():
    def p(pid):
        return models.ScoredPoint(id=pid, version=0, score=0.0, payload={})

    dense = [p("a"), p("b"), p("c")]
    sparse = [p("b"), p("c"), p("d")]
    fused = [x.id for x in retriever.rrf_fuse(dense, sparse)]
    assert fused[0] == "b"
    assert fused == [x.id for x in retriever.rrf_fuse(dense, sparse)]
    assert set(fused) == {"a", "b", "c", "d"}


def test_extra_file_cards_come_only_from_his_own_work_in_that_repo(monkeypatch):
    seen = {}
    monkeypatch.setattr(vector_store, "search_sparse", lambda v, limit, flt=None: seen.setdefault("flt", flt) and [])
    vector_store.search_sparse_file_cards({"indices": [], "values": []}, "me/Persona-Ai", 4)
    flt = seen["flt"]
    assert conditions(flt)[:2] == ("own", [])
    keys = {c.key: c.match.value for c in flt.must[1:]}
    assert keys == {"repo": "me/Persona-Ai", "kind": "file_card"}


def test_before_anything_was_indexed_there_is_nothing_to_delete_or_to_fill(monkeypatch):
    client = SimpleNamespace(collection_exists=lambda name: False)
    monkeypatch.setattr(vector_store, "get_client", lambda: client)
    assert vector_store.delete_repo("me/Diablo") == 0
    assert vector_store.cards_without_source() == []


def test_context_hides_personal_email_and_old_resume_link():
    from src.retrieval.retriever import RetrievedChunk

    chunk = RetrievedChunk(
        "me/repo",
        "README.md",
        "a" * 40,
        1,
        5,
        "doc",
        "Mail me at someone.name@gmail.com, resume https://drive.google.com/file/d/abc/view. Uses react@19.2.",
        0.5,
        1,
    )
    text = chunk.as_context()
    assert "gmail" not in text and "drive.google" not in text
    assert "react@19.2" in text
