"""The runs on the live site that GET /v1/status shows come from their result files."""

import json

import pytest

from src.services import status_service

RUN = {"run_at": "2026-12-28T09:30:28+00:00", "server_version": "2b368e0", "passed": {"all": {"hits": 7, "n": 9}}}
FILES = {"answer_eval": "ANSWER_RESULT", "match_eval": "MATCH_RESULT"}


@pytest.fixture
def status(client, http_mock, monkeypatch):
    http_mock.get("http://localhost:8100/v1/status").respond(503)
    monkeypatch.setattr(status_service.vector_store, "repo_names", lambda: [])
    return lambda: client.get("/v1/status").json()


@pytest.mark.parametrize("key", FILES)
def test_a_run_is_shown_with_its_date_and_version_and_without_its_cases(status, monkeypatch, tmp_path, key):
    path = tmp_path / "run.json"
    path.write_text(json.dumps({**RUN, "cases": [{"question": "not shown"}]}))
    monkeypatch.setattr(status_service, FILES[key], path)
    assert status()[key] == {"right": 7, "n": 9, "run_at": RUN["run_at"], "server_version": "2b368e0"}


@pytest.mark.parametrize("key", FILES)
@pytest.mark.parametrize("text", [None, "", "[]", "{}", '{"passed": {"all": null}}'])
def test_a_missing_or_strange_result_file_is_null(status, monkeypatch, tmp_path, key, text):
    path = tmp_path / "run.json"
    if text is not None:
        path.write_text(text)
    monkeypatch.setattr(status_service, FILES[key], path)
    assert status()[key] is None


def test_the_recorded_answer_run_is_the_sum_of_its_cases(status):
    found = status()["answer_eval"]
    cases = json.loads(status_service.ANSWER_RESULT.read_text())["cases"]
    assert (found["right"], found["n"]) == (sum(c["passed"] for c in cases), len(cases))
