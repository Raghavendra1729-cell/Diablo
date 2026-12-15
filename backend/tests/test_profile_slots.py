from src.retrieval import retriever
from src.retrieval.retriever import RetrievedChunk


def chunk(kind: str, name: str) -> RetrievedChunk:
    return RetrievedChunk("me/Repo", name, "sha", 1, 2, kind, "text", 0.5, 1)


def test_his_best_note_takes_the_last_place_when_no_note_came_back(monkeypatch):
    docs = [chunk("doc", f"d{i}.md") for i in range(6)]
    calls = []

    def fake_retrieve(query, *, top_k=None, kind=None, **_):
        calls.append(kind)
        return [chunk("profile", "contact.md")] if kind == "profile" else docs

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    found = retriever.search_for_answer("what's his email")
    assert [c.path for c in found] == ["d0.md", "d1.md", "d2.md", "d3.md", "d4.md", "contact.md"]
    assert calls == [None, "profile"]


def test_results_with_a_note_are_kept_as_they_are(monkeypatch):
    mixed = [chunk("doc", "README.md"), chunk("profile", "resume.md")]
    calls = []
    monkeypatch.setattr(retriever, "retrieve", lambda *a, kind=None, **k: calls.append(kind) or mixed)
    assert retriever.search_for_answer("what is his degree") == mixed
    assert calls == [None]


def test_no_note_indexed_keeps_every_slot(monkeypatch):
    docs = [chunk("doc", f"d{i}.md") for i in range(6)]
    monkeypatch.setattr(retriever, "retrieve", lambda *a, kind=None, **k: [] if kind == "profile" else docs)
    assert retriever.search_for_answer("what's his email") == docs
