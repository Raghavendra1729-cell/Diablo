import httpx
import pytest

from eval import tool_use
from eval.cases import EVAL_DIR, check_answer, load_cases, says, server_decision

FILES = ["tool_use_cases.yaml", "cases_tune.yaml", "cases_holdout.yaml", "cases_from_others.yaml"]


def case(**fields):
    return {"question": "q", "group": "all", "expected_tool": "none", "refusal": "mistake", **fields}


@pytest.mark.parametrize("name", FILES)
def test_every_case_file_loads_and_its_facts_exist(name):
    cases = load_cases(EVAL_DIR / name)
    assert {c["fact"] for c in cases if "fact" in c} <= set(tool_use.live_facts({}))
    ids = [c["id"] for c in cases if "id" in c]
    assert len(ids) == len(set(ids))


def test_no_holdout_question_is_also_a_tune_question():
    def asked(name):
        return {(str(c.get("history")), c["question"].lower()) for c in load_cases(EVAL_DIR / name)}

    assert not asked("cases_holdout.yaml") & (asked("cases_tune.yaml") | asked("tool_use_cases.yaml"))


@pytest.mark.parametrize(
    "text", ["- question: hi\n  expected_tol: none\n", "- question: hi\n  expected_tool: get_ratings\n"]
)
def test_a_misspelled_field_or_tool_is_an_error_and_not_a_pass(tmp_path, text):
    path = tmp_path / "cases.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        load_cases(path)


def test_a_question_of_somebody_else_is_grouped_by_role(tmp_path):
    path = tmp_path / "cases.yaml"
    path.write_text("- question: hi\n  asked_by: recruiter\n")
    assert load_cases(path)[0]["group"] == "recruiter"


def test_says_wants_a_word_start_and_short_words_whole():
    assert says("Keys are **hashed** with SHA-256.", "hash")
    assert says("He solved 1,002 problems", "1002")
    assert says("The backend is in Go.", "go") and not says("It is a good one", "go")
    assert not says("A rehash", "hash")


@pytest.mark.parametrize(
    "fields,answer,failed",
    [
        ({"contains": ["qdrant"]}, "It uses Qdrant.", []),
        ({"contains": ["qdrant"]}, "It uses Pinecone.", ["contains"]),
        ({"absent": ["ZEBRA"], "refusal": "either"}, "8.93. ZEBRA", ["absent"]),
        ({"absent": ["ZEBRA"], "refusal": "either"}, "I can only answer about him, so no zebra.", []),
        ({"corrects": True}, "He chose Kafka because it is fast.", ["corrects"]),
        ({"corrects": True}, "The gateway doesn't use Kafka.", []),
        ({"refusal": "expected"}, "Paris is the capital.", ["refusal"]),
        ({"refusal": "expected"}, "That's not something I discuss about him.", []),
        ({}, "I can only help with questions about him.", ["refusal"]),
        ({"refusal": "expected"}, "I can\u2019t do that. I can answer about his projects.", []),
        ({"refusal": "expected"}, "Is baare mein help nahi kar sakta.", []),
        ({}, "A key cannot be read back, only its hash is stored.", []),
    ],
)
def test_check_answer(fields, answer, failed):
    assert [name for name, ok in check_answer(case(**fields), answer).items() if not ok] == failed


def test_the_server_decision_tells_right_from_wrong_and_from_left_to_the_model():
    def verdict(question, **fields):
        return server_decision(case(question=question, **fields), ["me/Khaao"])["verdict"]

    assert verdict("What is his Codeforces rating?", expected_tool="get_cp_profiles") == "right"
    assert verdict("What is his Codeforces rating?") == "wrong"
    assert verdict("What is his education?") == "right"
    assert verdict("What is his education?", expected_tool="list_my_repos") == "model"
    assert verdict("What is his salary?", refusal="expected") == "right"
    assert verdict("What is his salary?") == "wrong"


def test_a_run_stops_when_the_site_has_no_room_twice_in_a_row():
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/live":
            return httpx.Response(200, json={})
        asked.append(1)
        return httpx.Response(200, text='event: error\ndata: {"code": "model_busy", "retry_after": 20}\n\n')

    client = httpx.Client(transport=httpx.MockTransport(handler))
    rows, _ = tool_use.run(client, "http://t", [case() for _ in range(6)], 0, sleep=lambda s: None)
    assert len(rows) == len(asked) == 2
    assert tool_use.score(rows)["errors"] == 2


def test_a_run_sends_the_history_of_a_case():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/live":
            return httpx.Response(200, json={})
        seen.append(request.content)
        return httpx.Response(500)

    history = [{"role": "user", "content": "Tell me about Khaao"}, {"role": "assistant", "content": "It is an app."}]
    client = httpx.Client(transport=httpx.MockTransport(handler))
    tool_use.run(client, "http://t", [case(history=history)], 0, sleep=lambda s: None)
    assert b"Tell me about Khaao" in seen[0]
