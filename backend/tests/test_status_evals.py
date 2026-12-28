"""The runs on the live site that GET /v1/status shows come from their result files."""

import json

import pytest

from src.services import status_service

PASSED = {"all": {"hits": 7, "n": 9, "ci": [0.45, 0.94]}, "refusal": {"hits": 5, "n": 5}, "messy": {"hits": 2, "n": 4}}
RUN = {"run_at": "2026-12-28T09:30:28+00:00", "server_version": "2b368e0", "passed": PASSED}
SHOWN = {
    "right": 7,
    "n": 9,
    "groups": {"refusal": {"right": 5, "n": 5}, "messy": {"right": 2, "n": 4}},
    "run_at": "2026-12-28T09:30:28+00:00",
    "server_version": "2b368e0",
}
FILES = {"answer_eval": "ANSWER_RESULT", "match_eval": "MATCH_RESULT"}


@pytest.fixture
def status(client, http_mock, monkeypatch):
    http_mock.get("http://localhost:8100/v1/status").respond(503)
    monkeypatch.setattr(status_service.vector_store, "repo_names", lambda: [])
    return lambda: client.get("/v1/status").json()


@pytest.mark.parametrize("key", FILES)
def test_a_run_is_shown_by_group_with_its_date_and_version(status, monkeypatch, tmp_path, key):
    path = tmp_path / "run.json"
    path.write_text(json.dumps(RUN))
    monkeypatch.setattr(status_service, FILES[key], path)
    assert status()[key] == {**SHOWN, "lookup_only": 0}


@pytest.mark.parametrize("key", FILES)
@pytest.mark.parametrize("text", [None, "", "[]", "{}", '{"passed": []}', '{"passed": {"all": null}}'])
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
    for part in ("right", "n"):
        assert sum(group[part] for group in found["groups"].values()) == found[part]


def test_a_miss_with_a_right_answer_and_a_lookup_too_many_is_counted(status):
    cases = json.loads(status_service.ANSWER_RESULT.read_text())["cases"]
    lookup_only = [c for c in cases if not c["passed"] and all(c["checks"].values())]
    assert [c["id"] for c in lookup_only] == ["c068", "c069", "c153", "c184"]
    assert all(set(c["tools_called"]) - {c["expected_tool"]} for c in lookup_only)
    assert status()["answer_eval"]["lookup_only"] == 4
