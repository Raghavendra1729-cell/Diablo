"""The live tools, /v1/live, the tool figures in /v1/status and repo discovery. Every site is a respx route."""

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest

from src.config import settings
from src.indexing import github, worker
from src.llm.llm_client import CallContext
from src.prompts.prompt_templates import build_system_prompt
from src.schemas import ChatRequest
from src.services import admin_service, chat_service, status_service
from src.tools import cp_tools, github_tools, live_common
from src.retrieval.retriever import RetrievedChunk
from tests.conftest import CONTEXT_CHUNK, tool_reply

CF = "https://codeforces.com/api"
KENKOOOO = "https://kenkoooo.com/atcoder/atcoder-api/v3/user"
GH = "https://api.github.com"
OWNER = settings.github_owner


def run(coro):
    return asyncio.run(coro)


def cf_routes(http_mock):
    return (
        http_mock.get(f"{CF}/user.info").respond(
            json={"status": "OK", "result": [{"rating": 1150, "maxRating": 1190, "rank": "newbie"}]}
        ),
        http_mock.get(f"{CF}/user.rating").respond(json={"status": "OK", "result": [{}, {}, {}]}),
        http_mock.get(f"{CF}/user.status").respond(
            json={
                "status": "OK",
                "result": [
                    {
                        "problem": {"contestId": 1900, "index": "A", "name": "Cover in Water"},
                        "verdict": "OK",
                        "programmingLanguage": "C++17",
                        "creationTimeSeconds": 1765900000,
                    },
                    {
                        "problem": {"contestId": 1900, "index": "B", "name": "Laura"},
                        "verdict": "WRONG_ANSWER",
                        "programmingLanguage": "C++17",
                        "creationTimeSeconds": 1765890000,
                    },
                ],
            }
        ),
    )


def lc_route(http_mock, status=200):
    body = {
        "data": {
            "matchedUser": {
                "submitStatsGlobal": {"acSubmissionNum": [{"difficulty": "All", "count": 912}]},
                "profile": {"ranking": 90000},
            },
            "userContestRanking": {
                "rating": 1650.4,
                "attendedContestsCount": 21,
                "topPercentage": 28.34,
                "globalRanking": 1,
            },
            "recentAcSubmissionList": [
                {"title": "Two Sum", "titleSlug": "two-sum", "timestamp": "1765900000", "lang": "cpp"}
            ],
        }
    }
    return http_mock.post("https://leetcode.com/graphql").respond(status, json=body)


def atcoder_routes(http_mock):
    http_mock.get(f"https://atcoder.jp/users/{settings.atcoder_handle}/history/json").respond(
        json=[{"NewRating": 400}, {"NewRating": 700}, {"NewRating": 650}]
    )
    http_mock.get(f"{KENKOOOO}/submissions").respond(
        json=[
            {"epoch_second": 1765800000, "problem_id": "abc300_a", "result": "WA", "language": "C++"},
            {"epoch_second": 1765900000, "problem_id": "abc301_a", "result": "AC", "language": "C++"},
        ]
    )
    http_mock.get(f"{KENKOOOO}/ac_rank").respond(json={"count": 150, "rank": 9000})


CHEF_PAGE = (
    '<div class="rating-number">\n 1420 </div><div class="rating-star"><span>&#9733;</span>'
    "<span>&#9733;</span><span>&#9733;</span></div><small>(Highest Rating 1503)</small>"
)


def codechef_route(http_mock, page=CHEF_PAGE):
    return http_mock.get(f"https://www.codechef.com/users/{settings.codechef_handle}").respond(text=page)


@pytest.fixture
def all_sites(http_mock):
    cf_routes(http_mock)
    lc_route(http_mock)
    atcoder_routes(http_mock)
    codechef_route(http_mock)
    return http_mock


def profile(site):
    return run(cp_tools.profiles(site))[0]


def test_codeforces_profile(http_mock):
    cf_routes(http_mock)
    p = profile("codeforces")
    assert (p["ok"], p["rating"], p["max_rating"], p["rank"], p["contests"]) == (True, 1150, 1190, "newbie", 3)
    assert p["recent"][0] == {
        "problem": "1900A Cover in Water",
        "verdict": "Accepted",
        "lang": "C++17",
        "at": "2025-12-16T15:46:40+00:00",
    }
    assert p["recent"][1]["verdict"] == "Wrong answer"
    assert p["source"] == "Codeforces official API" and p["fetched_at"]


def test_leetcode_profile_sends_a_user_agent_and_referer(http_mock):
    route = lc_route(http_mock)
    p = profile("leetcode")
    assert (p["rating"], p["solved"], p["rank"], p["contests"]) == (1650, 912, "Top 28.3%", 21)
    assert p["recent"][0]["problem"] == "Two Sum" and p["recent"][0]["lang"] == "cpp"
    sent = route.calls[0].request
    assert sent.headers["referer"] == "https://leetcode.com" and "Mozilla" in sent.headers["user-agent"]
    assert json.loads(sent.content)["variables"] == {"u": settings.leetcode_handle}


def test_atcoder_profile(http_mock):
    atcoder_routes(http_mock)
    p = profile("atcoder")
    assert (p["rating"], p["max_rating"], p["rank"], p["solved"], p["contests"]) == (650, 700, "brown", 150, 3)
    assert [r["problem"] for r in p["recent"]] == ["abc301_a", "abc300_a"]
    assert [r["verdict"] for r in p["recent"]] == ["Accepted", "Wrong answer"]


def test_atcoder_still_answers_when_the_submission_api_is_down(http_mock):
    atcoder_routes(http_mock)
    http_mock.get(f"{KENKOOOO}/submissions").respond(500)
    p = profile("atcoder")
    assert p["ok"] and p["rating"] == 650 and p["recent"] == []


def test_codechef_profile_is_read_from_the_page(http_mock):
    codechef_route(http_mock)
    p = profile("codechef")
    assert (p["ok"], p["rating"], p["max_rating"], p["rank"]) == (True, 1420, 1503, "3 star")


def test_codechef_page_that_cannot_be_read_is_unavailable(http_mock):
    codechef_route(http_mock, "<html>nothing here</html>")
    p = profile("codechef")
    assert p["ok"] is False and p["error"] == "unavailable" and p["rating"] is None


def test_one_failing_site_does_not_take_the_others_down(all_sites):
    lc_route(all_sites, status=503)
    result = run(cp_tools.get_cp_profiles("all"))
    by_site = {p["site"]: p for p in result.data["sites"]}
    assert result.success
    assert by_site["leetcode"] == {**by_site["leetcode"], "ok": False, "error": "unavailable"}
    assert by_site["codeforces"]["ok"] and by_site["atcoder"]["ok"] and by_site["codechef"]["ok"]
    assert "LeetCode" in result.message and "could not be read" in result.message


def test_every_site_failing_is_a_failed_result_not_an_exception(http_mock):
    for url in (f"{CF}/user.info", f"{CF}/user.rating", f"{CF}/user.status"):
        http_mock.get(url).respond(500)
    http_mock.post("https://leetcode.com/graphql").respond(500)
    http_mock.get(url=__import__("re").compile(r"https://(atcoder\.jp|kenkoooo\.com|www\.codechef\.com)/.*")).respond(
        500
    )
    result = run(cp_tools.get_cp_profiles("all"))
    assert result.success is False and result.error == "unavailable"


def test_result_text_is_compact_and_names_source_and_time_in_ist(all_sites):
    result = run(cp_tools.get_cp_profiles("codeforces"))
    assert result.message.startswith("Codeforces (via Codeforces official API, fetched ")
    assert (
        " IST): rating 1150, max 1190, rank newbie, 3 contests. Profile: "
        f"{PROFILE_URLS['codeforces']}. Recent: 1900A Cover in Water (Accepted, C++17" in result.message
    )
    full = run(cp_tools.get_cp_profiles("all")).message
    lines = full.splitlines()
    assert all(len(line) < 1500 for line in lines) and len(lines) == 5
    assert lines[-1] == f"GitHub profile: https://github.com/{OWNER}"


def test_the_site_argument_can_only_pick_a_site(all_sites):
    assert cp_tools.normalize_site(" LeetCode ") == "leetcode"
    assert cp_tools.normalize_site("cf") == "codeforces"
    for hostile in ("https://evil.example/u/x", "someone_else", ""):
        assert cp_tools.normalize_site(hostile) == "all"


def test_a_second_call_is_served_from_the_cache(http_mock):
    routes = cf_routes(http_mock)
    run(cp_tools.get_cp_profiles("codeforces"))

    async def again():
        return await cp_tools.get_cp_profiles("codeforces")

    assert run(again()).success
    assert [r.call_count for r in routes] == [1, 1, 1]


def test_two_calls_at_the_same_time_make_one_request(http_mock):
    routes = cf_routes(http_mock)

    async def both():
        return await asyncio.gather(cp_tools.profiles("codeforces"), cp_tools.profiles("codeforces"))

    first, second = run(both())
    assert first == second
    assert [r.call_count for r in routes] == [1, 1, 1]


def test_a_failed_site_is_not_asked_again_at_once(http_mock):
    route = http_mock.get(f"{CF}/user.info").respond(500)
    http_mock.get(f"{CF}/user.rating").respond(500)
    http_mock.get(f"{CF}/user.status").respond(500)

    async def twice():
        await cp_tools.profiles("codeforces")
        await cp_tools.profiles("codeforces")

    run(twice())
    assert route.call_count == 1


# GitHub

REPOS = [
    {
        "name": "old",
        "description": "older",
        "language": "Go",
        "stargazers_count": 0,
        "pushed_at": "2026-01-01T00:00:00Z",
        "html_url": f"https://github.com/{OWNER}/old",
        "fork": False,
    },
    {
        "name": "Newest",
        "description": "the newest one",
        "language": "Python",
        "stargazers_count": 3,
        "pushed_at": "2026-12-16T10:00:00Z",
        "html_url": f"https://github.com/{OWNER}/Newest",
        "fork": False,
    },
    {
        "name": "forked",
        "description": None,
        "language": "C",
        "stargazers_count": 9,
        "pushed_at": "2026-12-17T10:00:00Z",
        "html_url": f"https://github.com/{OWNER}/forked",
        "fork": True,
    },
]


@pytest.fixture
def gh(http_mock):
    http_mock.get(f"{GH}/users/{OWNER}/repos").respond(json=REPOS)
    return http_mock


def test_list_my_repos_skips_forks_and_sorts_by_push(gh):
    result = run(github_tools.list_my_repos(1))
    assert [r["name"] for r in result.data["repos"]] == ["Newest"]
    assert result.data["total_public"] == 3
    assert "3 public repositories" in result.message and "Newest (Python, 3 stars, pushed 2026-12-16)" in result.message
    assert "forked" not in result.message and "IST" in result.message


def test_a_repo_description_is_never_cut(gh):
    text = "word " * 69 + "last."
    line = github_tools._repo_line({**run(github_tools.repo_list())["repos"][0], "description": text})
    assert text in line and "…" not in line


def test_github_calls_use_the_token_only_when_there_is_one(gh, monkeypatch):
    route = gh.routes[0]
    monkeypatch.setattr(settings, "github_token", "")
    run(github_tools.repo_list())
    assert "authorization" not in route.calls[0].request.headers
    github_tools.live.clear_cache()
    monkeypatch.setattr(settings, "github_token", "tok")
    run(github_tools.repo_list())
    assert route.calls[1].request.headers["authorization"] == "Bearer tok"


def test_repo_activity_of_a_repo_that_is_not_his_is_refused_without_a_call(gh):
    for name in ("not-mine", "someone/else", "../../etc", f"{OWNER}/../x"):
        result = run(github_tools.get_repo_activity(name))
        assert result.success and "not one of his public repositories" in result.message
    assert gh.calls.call_count == 1  # only the repo list, never a per-repo call


def test_repo_activity_takes_the_words_a_visitor_uses_for_a_repo(http_mock):
    names = (
        "llm-gateway",
        "Multithreaded-Http-Server",
        "sasta-ollama",
        "Portfolio",
        "Old-Portfolio",
        "Saathi-App",
        "Menu-App",
    )
    listed = {"repos": [{"name": n} for n in names]}
    for asked, name in {
        "gateway": "llm-gateway",
        "LLM Gateway": "llm-gateway",
        "http server": "Multithreaded-Http-Server",
        "sasta ollama": "sasta-ollama",
        "portfolio": "Portfolio",
    }.items():
        assert github_tools._known_repo(listed, asked)["name"] == name
    for asked in ("app", "server gateway", "o", "", "-", "someone/llm-gateway"):
        assert github_tools._known_repo(listed, asked) is None


def test_repo_activity_for_a_known_repo_in_any_case(gh):
    gh.get(f"{GH}/repos/{OWNER}/Newest/commits").respond(
        json=[{"commit": {"message": "Add live tools\n\nlong body", "author": {"date": "2026-12-16T09:00:00Z"}}}]
    )
    gh.get(f"{GH}/repos/{OWNER}/Newest/languages").respond(json={"Python": 800, "HTML": 200})
    result = run(github_tools.get_repo_activity("newest"))
    assert result.success
    assert "Newest, 3 stars, last pushed 2026-12-16" in result.message
    assert "Python 80%, HTML 20%" in result.message and "Add live tools (2026-12-16)" in result.message
    assert "long body" not in result.message


def test_github_down_is_a_failed_result(http_mock):
    http_mock.get(f"{GH}/users/{OWNER}/repos").respond(403)
    for call in (github_tools.list_my_repos(), github_tools.get_repo_activity("x")):
        result = run(call)
        assert result.success is False and "could not be read" in result.message
    assert run(github_tools.summary()) == {"public_repos": None, "latest_push": None}


# profile links and rating history

PROFILE_URLS = {
    "codeforces": f"https://codeforces.com/profile/{settings.codeforces_handle}",
    "leetcode": f"https://leetcode.com/u/{settings.leetcode_handle}/",
    "atcoder": f"https://atcoder.jp/users/{settings.atcoder_handle}",
    "codechef": f"https://www.codechef.com/users/{settings.codechef_handle}",
}


def test_every_site_result_carries_its_profile_link_in_text_and_data(all_sites):
    result = run(cp_tools.get_cp_profiles("all"))
    assert {p["site"]: p["url"] for p in result.data["sites"]} == PROFILE_URLS
    for site, url in PROFILE_URLS.items():
        line = next(x for x in result.message.splitlines() if x.startswith(cp_tools.LABELS[site]))
        assert f"Profile: {url}." in line
    assert result.data["github_url"] == f"https://github.com/{OWNER}"
    assert f"GitHub profile: https://github.com/{OWNER}" in result.message


def test_one_site_is_asked_for_and_a_site_that_is_down_still_gives_its_link(http_mock):
    lc_route(http_mock, status=503)
    result = run(cp_tools.get_cp_profiles("leetcode"))
    assert result.success is False
    assert f"could not be read right now. Profile: {PROFILE_URLS['leetcode']}." in result.message
    assert "GitHub profile" not in result.message


def test_codeforces_history_is_first_contest_last_changes_and_total_change(http_mock):
    cf_routes(http_mock)
    changes = [(1700000000 + i * 86400 * 14, 1000 + 20 * i, 1020 + 20 * i) for i in range(7)]
    http_mock.get(f"{CF}/user.rating").respond(
        json={
            "status": "OK",
            "result": [{"ratingUpdateTimeSeconds": at, "oldRating": old, "newRating": new} for at, old, new in changes],
        }
    )
    p = profile("codeforces")
    assert p["contests"] == 7
    assert p["history"]["first"] == {"at": "2023-11-14", "rating": 1020}
    assert [(r["old"], r["new"]) for r in p["history"]["recent"]] == [
        (1060, 1080),
        (1080, 1100),
        (1100, 1120),
        (1120, 1140),
    ]
    assert p["history"]["change"] == 120
    text = cp_tools._line(p)
    assert "History: first rated contest 2023-11-14 at 1020; last 4 changes 2023-12-26 1060->1080" in text
    assert text.count("->") == 4 and "+120 since the first contest" in text
    assert len(text.split(" Recent:")[0]) < 600


def test_atcoder_history_skips_unrated_contests_and_keeps_the_text_short(http_mock):
    http_mock.get(f"https://atcoder.jp/users/{settings.atcoder_handle}/history/json").respond(
        json=[
            {"IsRated": False, "OldRating": 0, "NewRating": 0, "EndTime": "2025-01-05T21:00:00+09:00"},
            {"IsRated": True, "OldRating": 0, "NewRating": 400, "EndTime": "2025-02-01T21:00:00+09:00"},
            {"IsRated": True, "OldRating": 400, "NewRating": 700, "EndTime": "2025-03-01T21:00:00+09:00"},
            {"IsRated": True, "OldRating": 700, "NewRating": 650, "EndTime": "2025-04-01T21:00:00+09:00"},
        ]
    )
    http_mock.get(f"{KENKOOOO}/submissions").respond(json=[])
    http_mock.get(f"{KENKOOOO}/ac_rank").respond(json={"count": 5})
    p = profile("atcoder")
    assert p["history"]["count"] == 3 and p["history"]["first"] == {"at": "2025-02-01", "rating": 400}
    assert p["history"]["change"] == 250
    text = cp_tools._line(p)
    assert "last 3 changes 2025-02-01 0->400, 2025-03-01 400->700, 2025-04-01 700->650; +250 since" in text
    assert len(text) < 600


def test_leetcode_history_counts_attended_contests_only(http_mock):
    body = {
        "data": {
            "matchedUser": {"submitStatsGlobal": {"acSubmissionNum": []}, "profile": {}},
            "userContestRanking": {"rating": 1700, "attendedContestsCount": 2, "topPercentage": 10},
            "userContestRankingHistory": [
                {"attended": False, "rating": 1500, "contest": {"startTime": 1700000000}},
                {"attended": True, "rating": 1600, "contest": {"startTime": 1700600000}},
                {"attended": True, "rating": 1700, "contest": {"startTime": 1701200000}},
            ],
            "recentAcSubmissionList": [],
        }
    }
    http_mock.post("https://leetcode.com/graphql").respond(json=body)
    p = profile("leetcode")
    assert p["history"]["first"] == {"at": "2023-11-21", "rating": 1600}
    assert [(r["old"], r["new"]) for r in p["history"]["recent"]] == [(1500, 1600), (1600, 1700)]
    assert "+100 since the first contest" in cp_tools._line(p)


def test_a_site_without_history_just_has_no_history_line(all_sites):
    assert profile("codechef")["history"] is None and "History" not in cp_tools._line(profile("codechef"))
    assert profile("leetcode")["history"] is None  # the recorded reply has no contest history


def test_github_results_carry_the_profile_link(gh):
    gh.get(f"{GH}/repos/{OWNER}/Newest/commits").respond(json=[])
    gh.get(f"{GH}/repos/{OWNER}/Newest/languages").respond(json={"Python": 1})
    link = f"https://github.com/{OWNER}"
    listed = run(github_tools.list_my_repos())
    assert f"Profile: {link}." in listed.message and listed.data["profile_url"] == link
    activity = run(github_tools.get_repo_activity("Newest"))
    assert f"Profile: {link}." in activity.message and activity.data["profile_url"] == link
    assert link in run(github_tools.get_repo_activity("not-mine")).message


# prompt, chat flow, trace record


def test_the_live_rule_is_in_the_prompt_for_web_and_voice_without_any_handle():
    for channel in ("web", "voice"):
        prompt = build_system_prompt(channel)
        assert "- get_cp_profiles:" in prompt and "- list_my_repos:" in prompt and "- get_repo_activity:" in prompt
        assert "call the matching tool before you answer" in prompt
        for handle in (
            settings.codeforces_handle,
            settings.leetcode_handle,
            settings.atcoder_handle,
            settings.github_owner,
        ):
            assert handle.lower() not in prompt.lower()


def test_a_live_tool_result_is_answered_and_recorded_on_the_outcome(client, model, all_sites, retrieval, monkeypatch):
    seen = []
    from src.api import chat

    monkeypatch.setattr(chat.trace_service, "record", lambda ctx, outcome: seen.append(outcome))
    monkeypatch.setattr(chat_service, "search_for_answer", lambda q: [])
    call = {"name": "get_cp_profiles", "arguments": {"site": "codeforces"}}
    model.says(tool_reply(call), "His Codeforces rating is 1150.")
    resp = client.post("/v1/chat/stream", json={"message": "How good is he at competitive coding?"})
    assert "His Codeforces rating is 1150." in resp.text
    assert "No relevant context found." in model.requests[0]["messages"][-1]["content"]
    assert "rating 1150" in model.requests[1]["messages"][-1]["content"]
    outcome = seen[0]
    assert [(t["name"], t["ok"]) for t in outcome.tools] == [("get_cp_profiles", True)]
    assert isinstance(outcome.tools[0]["ms"], int)
    assert outcome.sources == []


def test_a_live_answer_does_not_show_chunks_that_nothing_names(client, model, all_sites, monkeypatch):
    call = {"name": "get_cp_profiles", "arguments": {}}
    model.says(tool_reply(call), "He is rated 1150 on Codeforces.")
    resp = client.post("/v1/chat/stream", json={"message": "How good is he at competitive coding?"})
    assert "event: sources\ndata: []" in resp.text


def test_a_tool_that_fails_is_recorded_as_not_ok(client, model, http_mock, monkeypatch):
    seen = []
    from src.api import chat

    monkeypatch.setattr(chat.trace_service, "record", lambda ctx, outcome: seen.append(outcome))
    http_mock.get(f"{GH}/users/{OWNER}/repos").respond(500)
    model.says(tool_reply({"name": "list_my_repos", "arguments": {}}), "I could not reach GitHub just now.")
    client.post("/v1/chat/stream", json={"message": "Show me what he has on GitHub"})
    assert [(t["name"], t["ok"]) for t in seen[0].tools] == [("list_my_repos", False)]


def test_a_chat_without_tools_records_an_empty_list(model):
    model.says("Hello.")
    ctx = CallContext(request_id="req_x", visitor_id="v", channel="web")
    outcome = run(chat_service.answer(ChatRequest(message="What did he build?"), ctx))
    assert outcome.tools == []


# /v1/live and /v1/status


def test_live_endpoint_has_the_contract_keys(client, all_sites):
    all_sites.get(f"{GH}/users/{OWNER}/repos").respond(json=REPOS)
    body = client.get("/v1/live").json()
    assert set(body) == {"fetched_at", "cp", "github"}
    assert [p["site"] for p in body["cp"]] == ["codeforces", "leetcode", "atcoder", "codechef"]
    cf = body["cp"][0]
    assert cf["handle"] == settings.codeforces_handle and cf["url"].endswith(f"/profile/{settings.codeforces_handle}")
    assert (cf["ok"], cf["rating"], cf["max_rating"], cf["rank"], cf["solved"]) == (True, 1150, 1190, "newbie", None)
    assert body["cp"][1]["solved"] == 912
    assert body["github"] == {
        "public_repos": 3,
        "latest_push": {
            "repo": "Newest",
            "url": f"https://github.com/{OWNER}/Newest",
            "pushed_at": "2026-12-16T10:00:00Z",
        },
    }


def test_live_endpoint_with_every_site_down_is_still_200_with_nulls(client, http_mock):
    http_mock.route().respond(500)
    resp = client.get("/v1/live")
    body = resp.json()
    assert resp.status_code == 200
    assert all(p["ok"] is False and p["rating"] is None for p in body["cp"])
    assert body["github"] == {"public_repos": None, "latest_push": None}


def test_repeated_live_requests_make_one_upstream_request(client, all_sites):
    repos = all_sites.get(f"{GH}/users/{OWNER}/repos").respond(json=REPOS)
    for _ in range(3):
        assert client.get("/v1/live").status_code == 200
    assert repos.call_count == 1


def test_status_has_usage_tools_and_tool_eval_as_nulls_without_a_database(client, http_mock, monkeypatch, tmp_path):
    http_mock.get("http://localhost:8100/v1/status").respond(503)
    monkeypatch.setattr(status_service, "TOOL_EVAL_RESULT", tmp_path / "missing.json")
    monkeypatch.setattr(status_service.vector_store, "repo_names", lambda: [])
    body = client.get("/v1/status").json()
    assert body["usage"] == {"answers_24h": None, "answers_7d": None, "answers_total": None}
    assert body["tools"] == {"calls_7d": None, "ok_7d": None, "success_rate_7d": None, "by_tool": []}
    assert body["tool_eval"] is None
    assert body["webhooks"] == {
        "enabled": bool(settings.github_webhook_secret),
        "last_received_at": None,
        "received_7d": None,
    }


def test_status_tool_eval_is_read_from_the_result_file(client, http_mock, monkeypatch, tmp_path):
    http_mock.get("http://localhost:8100/v1/status").respond(503)
    monkeypatch.setattr(status_service.vector_store, "repo_names", lambda: [])
    result = {
        "run_at": "2026-12-17T10:00:00+00:00",
        "git_sha": "abc1234",
        "n": 20,
        "tool_selection_accuracy": 0.9,
        "live_fact_rate": 0.85,
        "latency_p50_ms": 3000,
        "latency_p95_ms": 7000,
        "cases": [{"question": "not exposed"}],
    }
    path = tmp_path / "tool_use.json"
    path.write_text(json.dumps(result))
    monkeypatch.setattr(status_service, "TOOL_EVAL_RESULT", path)
    body = client.get("/v1/status").json()
    assert body["tool_eval"] == {k: v for k, v in result.items() if k != "cases"}


# repo discovery


class FakePool:
    @asynccontextmanager
    async def connection(self):
        yield None


def listed(name, created="2026-12-18T00:00:00Z", fork=False, archived=False):
    return {
        name.lower(): {
            "full_name": name,
            "description": None,
            "fork": fork,
            "archived": archived,
            "pushed_at": None,
            "created_at": created,
        }
    }


def test_discovery_adds_only_new_non_fork_non_archived_repos_after_the_cutoff(monkeypatch):
    facts = {}
    for entry in (
        listed(f"{OWNER}/Fresh"),
        listed(f"{OWNER}/Known"),
        listed(f"{OWNER}/Disabled"),
        listed(f"{OWNER}/Old", created="2025-01-01T00:00:00Z"),
        listed(f"{OWNER}/Forked", fork=True),
        listed(f"{OWNER}/Archived", archived=True),
        {f"{OWNER}/hidden".lower(): {**listed(f"{OWNER}/Hidden")[f"{OWNER}/hidden".lower()], "private": True}},
    ):
        facts |= entry
    added = []
    seen_pool = FakePool()

    async def owner_repos(owner):
        return facts

    async def all_names(conn):
        return [f"{OWNER}/known", f"{OWNER}/DISABLED"]

    async def upsert_repo(pool, full_name, enabled, include_paths, *rest):
        assert pool is seen_pool
        added.append((full_name, enabled, include_paths))

    monkeypatch.setattr(github, "owner_repos", owner_repos)
    monkeypatch.setattr(worker.repos, "all_names", all_names)
    monkeypatch.setattr(worker, "upsert_repo", upsert_repo)
    assert run(worker.discover_repos(seen_pool)) == 1
    assert added == [(f"{OWNER}/Fresh", True, None)]


def test_discovery_survives_a_github_failure(monkeypatch):
    async def owner_repos(owner):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(github, "owner_repos", owner_repos)
    assert run(worker.discover_repos(FakePool())) == 0


def test_a_repo_that_cannot_be_added_does_not_stop_the_others(monkeypatch):
    facts = listed(f"{OWNER}/A") | listed(f"{OWNER}/B")
    added = []

    async def owner_repos(owner):
        return facts

    async def all_names(conn):
        return []

    async def upsert_repo(pool, full_name, *rest):
        if full_name.endswith("/A"):
            raise RuntimeError("database busy")
        added.append(full_name)

    monkeypatch.setattr(github, "owner_repos", owner_repos)
    monkeypatch.setattr(worker.repos, "all_names", all_names)
    monkeypatch.setattr(worker, "upsert_repo", upsert_repo)
    assert run(worker.discover_repos(FakePool())) == 1 and added == [f"{OWNER}/B"]


# repos that are no longer public


RULES = {"include_paths": None, "third_party_paths": None, "own_work": False, "indexed_at": None}
RATE_LIMIT = httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1"})
PRIVATE = httpx.Response(200, json={"fork": False, "private": True})
PUBLIC = httpx.Response(200, json={"fork": False, "private": False})


@pytest.fixture
def removed(monkeypatch):
    names = []

    async def upsert_repo(pool, full_name, enabled, *rules):
        assert enabled is False
        names.append(full_name)

    monkeypatch.setattr(worker, "upsert_repo", upsert_repo)
    monkeypatch.setattr(github, "_owner_repos_cache", {})
    monkeypatch.setattr(github, "_backoff", lambda attempt, error: 0)
    return names


def _answer(route, answer):
    route.mock(side_effect=answer) if isinstance(answer, Exception) else route.mock(return_value=answer)


def _reconcile(http_mock, monkeypatch, one_repo, whole_list=None):
    async def list_enabled(conn):
        return [{"id": i, "full_name": f"{OWNER}/{n}", "indexed_sha": "a", **RULES} for i, n in enumerate("AB")]

    monkeypatch.setattr(worker.repos, "list_enabled", list_enabled)
    first = {"full_name": f"{OWNER}/A", "fork": False}
    _answer(http_mock.get(f"{GH}/users/{OWNER}/repos"), whole_list or httpx.Response(200, json=[first]))
    _answer(http_mock.get(f"{GH}/repos/{OWNER}/B"), one_repo)
    assert run(worker.reconcile(FakePool())) == 0


@pytest.mark.parametrize("answer", [PRIVATE, httpx.Response(404)])
def test_a_repo_that_was_made_private_or_deleted_is_removed(http_mock, monkeypatch, removed, answer):
    _reconcile(http_mock, monkeypatch, answer)
    assert removed == [f"{OWNER}/B"]


@pytest.mark.parametrize("answer", [PUBLIC, RATE_LIMIT, httpx.Response(500), httpx.ReadTimeout("slow")])
def test_any_other_answer_keeps_the_repo(http_mock, monkeypatch, removed, answer):
    _reconcile(http_mock, monkeypatch, answer)
    assert removed == []


@pytest.mark.parametrize("answer", [RATE_LIMIT, httpx.Response(500), httpx.ReadTimeout("slow")])
def test_a_failed_repo_list_removes_nothing(http_mock, monkeypatch, removed, answer):
    _reconcile(http_mock, monkeypatch, httpx.Response(404), whole_list=answer)
    assert removed == []


def _one_job(http_mock, monkeypatch, answer):
    """Runs one push job. No other GitHub route is mocked, so reading anything of the repo fails the test."""
    failed = []

    async def claim(pool):
        return {"id": 1, "kind": "push", "attempts": 1}, {"full_name": f"{OWNER}/B", "indexed_sha": "a", **RULES}

    async def fail(pool, job, repo, error):
        failed.append(type(error).__name__)

    monkeypatch.setattr(worker, "_claim", claim)
    monkeypatch.setattr(worker, "_fail", fail)
    _answer(http_mock.get(f"{GH}/repos/{OWNER}/B"), answer)
    assert run(worker.process_one(FakePool())) is True
    return failed


@pytest.mark.parametrize("answer", [PRIVATE, httpx.Response(404)])
def test_a_job_for_a_private_repo_reads_nothing_and_removes_it(http_mock, monkeypatch, removed, answer):
    assert _one_job(http_mock, monkeypatch, answer) == ["NotPublic"]
    assert removed == [f"{OWNER}/B"]


@pytest.mark.parametrize(
    ("answer", "error"), [(RATE_LIMIT, "GitHubRateLimited"), (httpx.ReadTimeout("slow"), "ReadTimeout")]
)
def test_a_job_that_cannot_ask_is_tried_again_and_removes_nothing(http_mock, monkeypatch, removed, answer, error):
    assert _one_job(http_mock, monkeypatch, answer) == [error]
    assert removed == []


def test_removing_a_repo_clears_its_points_and_the_caches(monkeypatch):
    done = []

    async def get(conn, name):
        return {"full_name": f"{OWNER}/B", "enabled": True}

    async def upsert(conn, *args):
        return {"id": 1}

    async def note(conn, *args):
        done.append(args)

    monkeypatch.setattr(worker.repos, "get", get)
    monkeypatch.setattr(worker.repos, "upsert", upsert)
    monkeypatch.setattr(worker.repos, "clear_indexed", note)
    monkeypatch.setattr(worker.jobs, "cancel_queued", note)
    monkeypatch.setattr(worker.vector_store, "delete_repo", lambda name: done.append(name))
    files = {(f"{OWNER}/B", "s", "a.py"): ["secret"], (f"{OWNER}/A", "s", "a.py"): ["open"]}
    monkeypatch.setattr(worker.code_reader, "_cache", worker.code_reader.OrderedDict(files))
    monkeypatch.setattr(worker.retriever, "_repo_names_cache", (0.0, [f"{OWNER}/B"]))
    run(worker.upsert_repo(FakePool(), f"{OWNER}/B", False, None))
    assert f"{OWNER}/B" in done
    assert list(worker.code_reader._cache) == [(f"{OWNER}/A", "s", "a.py")]
    assert worker.retriever._repo_names_cache is None


def test_the_live_tools_do_not_show_a_private_repo(http_mock):
    hidden = {**REPOS[0], "name": "Hidden", "private": True}
    http_mock.get(f"{GH}/users/{OWNER}/repos").respond(json=[hidden, *REPOS])
    listed = run(github_tools.list_my_repos())
    assert "Hidden" not in listed.message and listed.data["total_public"] == len(REPOS)
    live_common.clear_cache()
    assert "not one of his public repositories" in run(github_tools.get_repo_activity("Hidden")).message


@pytest.mark.parametrize(("answer", "status"), [(PRIVATE, 409), (httpx.Response(404), 409), (PUBLIC, 200)])
def test_admin_does_not_add_a_private_repo(client, http_mock, monkeypatch, answer, status):
    async def upsert_repo(pool, full_name, enabled, *rules):
        return {"full_name": full_name, "enabled": enabled, "include_paths": None}

    monkeypatch.setattr(settings, "admin_key", "k" * 32)
    monkeypatch.setattr(admin_service, "get_pool", FakePool)
    monkeypatch.setattr(worker, "upsert_repo", upsert_repo)
    http_mock.get(f"{GH}/repos/{OWNER}/B").mock(return_value=answer)
    resp = client.post("/admin/repos", json={"full_name": f"{OWNER}/B"}, headers={"X-Admin-Key": "k" * 32})
    assert resp.status_code == status


# routed before the model

NOTE = RetrievedChunk(
    repo="Raghavendra1729-cell/Raghavendra1729-cell",
    path="notes.md",
    sha="b" * 40,
    start_line=1,
    end_line=3,
    kind="profile",
    score=0.9,
    rank=0,
    text="OLD-NOTE: his Codeforces rating is 999.",
)


def test_a_coding_question_gets_live_data_first_and_keeps_his_notes_after_it(client, model, all_sites, monkeypatch):
    seen = []
    from src.api import chat

    monkeypatch.setattr(chat.trace_service, "record", lambda ctx, outcome: seen.append(outcome))
    monkeypatch.setattr(chat_service, "search_for_answer", lambda q: [NOTE, CONTEXT_CHUNK])
    model.says("He is rated 1150 on Codeforces.")
    client.post("/v1/chat/stream", json={"message": "What is his Codeforces rating?"})
    assert model.calls == 1
    context = model.requests[0]["messages"][-1]["content"]
    assert context.index("<context>\nLIVE DATA") >= 0 and "rating 1150" in context
    assert context.index("LIVE DATA") < context.index("OLD-NOTE") < context.index("multithreaded HTTP server")
    assert seen[0].tools[0]["name"] == "get_cp_profiles" and seen[0].tools[0]["routed"] is True
    assert seen[0].tools[0]["ok"] is True


def test_a_profile_link_question_is_routed_and_answered_with_the_link(client, model, all_sites, monkeypatch):
    monkeypatch.setattr(chat_service, "search_for_answer", lambda q: [NOTE])
    model.says("His LeetCode profile is " + PROFILE_URLS["leetcode"])
    resp = client.post("/v1/chat/stream", json={"message": "What is his LeetCode profile link?"})
    assert PROFILE_URLS["leetcode"] in resp.text and model.calls == 1
    context = model.requests[0]["messages"][-1]["content"]
    assert f"Profile: {PROFILE_URLS['leetcode']}." in context and "OLD-NOTE" in context


def test_a_contest_wins_question_keeps_his_notes_next_to_the_live_data(client, model, all_sites, monkeypatch):
    monkeypatch.setattr(chat_service, "search_for_answer", lambda q: [NOTE])
    model.says("He ranked 1st in a sprint.")
    client.post("/v1/chat/stream", json={"message": "What contests has he won or placed in?"})
    context = model.requests[0]["messages"][-1]["content"]
    assert context.index("LIVE DATA") < context.index("OLD-NOTE")


def test_a_routed_source_that_is_down_is_said_so_in_the_live_data(client, model, http_mock, monkeypatch):
    monkeypatch.setattr(chat_service, "search_for_answer", lambda q: [NOTE])
    http_mock.get(f"{CF}/user.info").respond(500)
    http_mock.get(f"{CF}/user.rating").respond(500)
    http_mock.get(f"{CF}/user.status").respond(500)
    model.says("I couldn't fetch Codeforces right now.")
    client.post("/v1/chat/stream", json={"message": "What is his Codeforces rating?"})
    context = model.requests[0]["messages"][-1]["content"]
    assert "LIVE DATA" in context and "could not be read right now" in context
    assert f"Profile: https://codeforces.com/profile/{settings.codeforces_handle}" in context


def test_a_repo_question_keeps_code_chunks_and_puts_live_data_first(client, model, gh, monkeypatch):
    gh.get(f"{GH}/repos/{OWNER}/Multithreaded-Http-Server/commits").respond(
        json=[{"commit": {"message": "Fix pool", "author": {"date": "2026-12-16T09:00:00Z"}}}]
    )
    gh.get(f"{GH}/repos/{OWNER}/Multithreaded-Http-Server/languages").respond(json={"C++": 10})
    gh.get(f"{GH}/users/{OWNER}/repos").respond(
        json=[{**REPOS[1], "name": "Multithreaded-Http-Server", "html_url": "https://github.com/x/y"}]
    )
    model.says("His latest commit there was Fix pool.")
    client.post("/v1/chat/stream", json={"message": "What are the latest commits on Multithreaded-Http-Server?"})
    context = model.requests[0]["messages"][-1]["content"]
    assert context.index("LIVE DATA") < context.index("multithreaded HTTP server")
    assert "Fix pool" in context


# index info line


def test_the_context_says_when_each_repo_was_indexed(client, model, monkeypatch):
    from datetime import datetime, timezone

    seen = []

    class Pool:
        def connection(self):
            return FakePool().connection()

    async def indexed_info(conn, names):
        seen.append(names)
        return [
            {
                "full_name": CONTEXT_CHUNK.repo,
                "indexed_sha": "abcdef1234567890",
                "indexed_at": datetime(2026, 12, 17, 13, 10, tzinfo=timezone.utc),
            }
        ]

    monkeypatch.setattr(chat_service, "get_pool", lambda: Pool())
    monkeypatch.setattr(chat_service.repo_rows, "indexed_info", indexed_info)
    model.says("It uses a thread pool.")
    client.post("/v1/chat/stream", json={"message": "How does the server handle connections?"})
    context = model.requests[0]["messages"][-1]["content"]
    assert seen == [[CONTEXT_CHUNK.repo]]
    assert f"INDEX INFO: {CONTEXT_CHUNK.repo} indexed 2026-12-17 18:40 IST at commit abcdef1." in context
    assert context.index("INDEX INFO") > context.index("multithreaded HTTP server")


def test_a_database_error_leaves_the_index_line_out_and_the_answer_goes_on(client, model, monkeypatch):
    def broken():
        raise RuntimeError("no pool")

    monkeypatch.setattr(chat_service, "get_pool", broken)
    model.says("It uses a thread pool.")
    resp = client.post("/v1/chat/stream", json={"message": "How does the server handle connections?"})
    assert "It uses a thread pool." in resp.text
    assert "INDEX INFO" not in model.requests[0]["messages"][-1]["content"]
