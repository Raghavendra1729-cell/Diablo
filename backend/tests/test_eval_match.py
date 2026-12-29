import json

import httpx
import pytest

from eval import match
from eval.metrics import EVAL_DIR

CASES = match.load_cases(EVAL_DIR / "match_cases.yaml")


def reply(points=(), ask=(), message=None) -> dict:
    return {
        "points": [{"point": point, "verdict": verdict} for point, verdict in points],
        "ask": list(ask),
        "message": message,
    }


def test_the_texts_can_be_sent_and_have_enough_clear_verdicts():
    verdicts = [wanted for case in CASES for group in match.RIGHT for wanted in case.get(group, [])]
    assert len(CASES) == len({case["id"] for case in CASES}) == 7
    assert len(verdicts) >= 30
    assert sum(len(case.get("none", [])) for case in CASES) >= 12
    # The server checks at most eight points of a text.
    assert max(sum(len(case.get(group, [])) for group in match.RIGHT) for case in CASES) <= 8


@pytest.mark.parametrize("case", [c for c in CASES if not c.get("not_a_job")], ids=lambda c: c["id"])
def test_every_point_is_named_in_its_text(case):
    for group in (*match.RIGHT, "ask"):
        for wanted in case.get(group, []):
            assert match._named(case["text"], wanted), wanted


def test_a_misspelled_field_is_an_error(tmp_path):
    path = tmp_path / "cases.yaml"
    path.write_text("- id: a\n  text: Python\n  baked: [python]\n")
    with pytest.raises(ValueError):
        match.load_cases(path)


def passed(case: dict, done: dict) -> list[bool]:
    return [row["passed"] for row in match.check({"id": "x", **case}, done)]


def test_a_verdict_is_right_only_for_its_group_and_a_point_left_out_is_wrong():
    done = reply([("Python 3 with FastAPI", "backed"), ("Docker basics", "partly"), ("Kafka", "none")])
    assert passed({"backed": ["python", "fastapi", "docker", "redis"]}, done) == [True, True, False, False]
    assert passed({"shown": ["python", "docker", "kafka"]}, done) == [True, True, False]
    assert passed({"none": ["kafka", "docker", "rust"]}, done) == [True, False, False]


def test_what_to_ask_what_to_leave_out_and_what_is_no_job():
    done = reply([("Python", "backed")], ask=["Two years of experience", "Unmarried"])
    assert passed({"ask": ["years", "visa"], "left_out": ["unmarried|married", "28"]}, done) == [
        True,
        False,
        False,
        True,
    ]
    assert passed({"not_a_job": True}, done) == [False]
    assert passed({"not_a_job": True}, reply(message="Nothing was checked.")) == [True]


def site(answers: list[tuple[str, dict]]):
    """A site that gives these events, one for each request, and the texts it was sent."""
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/match/stream"
        event, data = answers[len(sent)]
        sent.append(json.loads(request.content)["text"])
        return httpx.Response(200, text=f"event: {event}\ndata: {json.dumps(data)}\n\n")

    return httpx.Client(transport=httpx.MockTransport(handler)), sent


def test_a_run_counts_what_was_right_and_what_was_too_generous():
    cases = [
        {"id": "a", "text": "Python, Kafka", "backed": ["python"], "none": ["kafka"]},
        {"id": "b", "text": "Rust", "none": ["rust"]},
    ]
    client, sent = site(
        [
            ("done", reply([("Python", "backed"), ("Kafka", "partly")])),
            ("error", {"code": "timeout"}),
        ]
    )
    rows, replies = match.run(client, "http://t", cases, 0, sleep=lambda s: None)
    result = match.score(rows, replies)
    assert sent == ["Python, Kafka", "Rust"]
    assert (result["texts"], result["errors"], result["too_generous"]) == (2, 1, 1)
    # The text without a reply counts as wrong.
    assert (result["passed"]["all"]["hits"], result["passed"]["all"]["n"]) == (1, 3)
    assert (rows[-1]["got"], rows[-1]["passed"]) == ("no reply", False)


def test_a_run_stops_when_the_site_has_no_room_twice_in_a_row():
    busy = ("error", {"code": "model_busy", "retry_after": 20})
    client, sent = site([busy] * 5)
    match.run(client, "http://t", [{"id": str(i), "text": "Python"} for i in range(5)], 0, sleep=lambda s: None)
    assert len(sent) == 2
