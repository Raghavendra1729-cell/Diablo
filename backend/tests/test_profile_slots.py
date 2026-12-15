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


def test_a_message_with_several_questions_is_searched_one_question_at_a_time(monkeypatch):
    answers = {
        "what databases has he used": [chunk("doc", "db.md"), chunk("doc", "db2.md")],
        "has he used Docker": [chunk("doc", "docker.md")],
        "what is his CGPA at both institutions": [chunk("profile", "resume.md")],
    }
    monkeypatch.setattr(retriever, "retrieve", lambda q, *, top_k=None, kind=None, **_: [] if kind else answers[q])
    found = retriever.search_for_answer(
        "a few questions: 1) what databases has he used, 2) has he used Docker, 3) what is his CGPA at both institutions"
    )
    assert [c.path for c in found] == ["db.md", "docker.md", "resume.md", "db2.md"]


def test_one_or_two_questions_are_one_search():
    assert retriever.question_parts("does he do both scaler and bits? cgpa for each") == [
        "does he do both scaler and bits",
        "cgpa for each",
    ]


def test_a_lead_in_before_the_questions_is_not_searched():
    assert retriever.question_parts("Quick screen: where does he study? what's his rating? does he know Docker?") == [
        "where does he study",
        "what's his rating",
        "does he know Docker?",
    ]


def test_a_message_with_many_questions_is_one_search(monkeypatch):
    queries = []
    monkeypatch.setattr(retriever, "retrieve", lambda q, *, top_k=None, kind=None, **_: queries.append(q) or [])
    message = "what is it? " * 60
    retriever.search_for_answer(message)
    assert queries == [message]
