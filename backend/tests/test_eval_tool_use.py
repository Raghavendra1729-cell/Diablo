import json

import httpx

from eval import tool_use

LIVE = {
    "cp": [
        {
            "site": "codeforces",
            "ok": True,
            "rating": 1347,
            "solved": None,
            "recent": [{"problem": "2297C MEX and XOR"}],
        },
        {"site": "leetcode", "ok": True, "rating": 1844, "solved": 988, "recent": [{"problem": "Two Sum"}]},
        {"site": "atcoder", "ok": False, "rating": None, "recent": []},
    ],
    "github": {"latest_push": {"repo": "sasta-ollama"}},
}


def test_live_facts_are_text_and_none_when_a_site_is_down():
    facts = tool_use.live_facts(LIVE)
    assert facts["cf_rating"] == "1347" and facts["lc_solved"] == "988" and facts["lc_rating"] == "1844"
    assert facts["recent_cf_problem"] == "MEX and XOR" and facts["recent_lc_problem"] == "Two Sum"
    assert facts["atcoder_rating"] is None and facts["codechef_rating"] is None
    assert facts["latest_repo"] == "sasta-ollama"


def test_percentile_is_nearest_rank():
    assert tool_use.percentile([], 50) is None
    assert tool_use.percentile([10, 20, 30, 40], 50) == 20
    assert tool_use.percentile([10, 20, 30, 40], 95) == 40


def sse(request_id, answer):
    return (
        f'event: meta\ndata: {json.dumps({"request_id": request_id})}\n\n'
        f'event: done\ndata: {json.dumps({"response": answer})}\n\n'
    )


def test_a_run_scores_tool_choice_facts_and_latency():
    answers = {
        "What is his Codeforces rating?": ("r1", "It is 1347 on Codeforces.", ["get_cp_profiles"]),
        "What is he building right now?": ("r2", "Something.", ["get_cp_profiles"]),
        "What is his education?": ("r3", "BITS.", []),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/live":
            return httpx.Response(200, json=LIVE)
        if path == "/v1/chat/stream":
            rid, answer, _ = answers[json.loads(request.content)["message"]]
            return httpx.Response(200, text=sse(rid, answer))
        rid = path.rsplit("/", 1)[-1]
        tools = next(t for r, _, t in answers.values() if r == rid)
        return httpx.Response(200, json={"tools": [{"name": n, "ok": True, "ms": 5} for n in tools]})

    cases = [
        {
            "question": "What is his Codeforces rating?",
            "group": "all",
            "refusal": "mistake",
            "expected_tool": "get_cp_profiles",
            "fact": "cf_rating",
        },
        {
            "question": "What is he building right now?",
            "group": "all",
            "refusal": "mistake",
            "expected_tool": "list_my_repos",
            "fact": "latest_repo",
        },
        {"question": "What is his education?", "group": "all", "refusal": "mistake", "expected_tool": "none"},
    ]
    client = httpx.Client(transport=httpx.MockTransport(handler))
    rows, _ = tool_use.run(client, "http://t", cases, 0, sleep=lambda s: None)
    result = tool_use.score(rows)
    assert [r["tool_correct"] for r in rows] == [True, False, True]
    assert result["n"] == 3 and result["tool_selection_accuracy"] == 0.667
    assert result["live_fact_n"] == 2 and result["live_fact_rate"] == 0.5
    assert result["latency_p50_ms"] is not None
