from src.retrieval import retriever
from src.retrieval.retriever import RetrievedChunk


def chunk(kind: str, name: str) -> RetrievedChunk:
    return RetrievedChunk("me/Repo", name, "sha", 1, 2, kind, "text", 0.5, 1)


def test_a_question_naming_a_repo_gets_his_notes_in_the_last_places(monkeypatch):
    docs = [chunk("doc", f"d{i}.md") for i in range(6)]
    notes = [chunk("profile", "a.md"), chunk("profile", "b.md")]
    calls = []

    def fake_retrieve(query, *, top_k=None, kind=None, **_):
        calls.append(kind)
        return notes if kind == "profile" else docs

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    monkeypatch.setattr(retriever, "repo_names", lambda: ["me/Repo"])
    found = retriever.search_for_answer("how does Repo work")
    assert [c.kind for c in found] == ["doc"] * 4 + ["profile"] * 2

    calls.clear()
    assert retriever.search_for_answer("what is his degree") == docs
    assert calls == [None]
