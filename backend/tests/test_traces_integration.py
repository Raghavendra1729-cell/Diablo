"""Traces and a chat that survives a missing database. Needs Postgres only."""

import json
import time

import pytest
from fastapi.testclient import TestClient

import main
from src.config import settings
from src.embeddings import embedder
from src.services import match_service, status_service
from tests.conftest import CONTEXT_CHUNK

pytestmark = pytest.mark.integration

QUESTION = "What did he build with sockets, secret-question-text?"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(settings, "worker_enabled", False)
    monkeypatch.setattr(embedder, "get_embedder", lambda: None)
    monkeypatch.setattr(embedder, "get_sparse_embedder", lambda: None)
    monkeypatch.setattr(status_service, "_gateway_cache", None)
    with TestClient(main.app) as client:
        yield client


def wait_for_trace(app, request_id):
    for _ in range(40):
        resp = app.get(f"/v1/trace/{request_id}")
        if resp.status_code == 200:
            return resp
        time.sleep(0.05)
    return resp


def test_trace_is_saved_for_a_chat_answer_and_readable(pg, app, model):
    model.says("He built an HTTP server.")
    chat = app.post("/v1/chat/stream", json={"message": QUESTION})
    assert chat.status_code == 200 and "event: done" in chat.text
    request_id = chat.headers["x-request-id"]

    trace = wait_for_trace(app, request_id).json()
    assert trace["request_id"] == request_id and trace["channel"] == "web"
    assert [s["name"] for s in trace["stages"]] == ["guardrails", "retrieve", "model"]
    assert all(isinstance(s["ms"], int) for s in trace["stages"])
    assert [(p["name"], p["part_of"]) for p in trace["parts"]] == [
        ("search", "retrieve"),
        ("read_code", "retrieve"),
        ("model_wait", "model"),
        ("thinking", "model"),
    ]
    assert trace["chunks"] == [
        {
            "repo": CONTEXT_CHUNK.repo,
            "path": CONTEXT_CHUNK.path,
            "sha": CONTEXT_CHUNK.sha,
            "start_line": 41,
            "end_line": 78,
            "score": 0.8,
            "kind": "code",
            "rank": 1,
            "used": True,
        }
    ]
    assert trace["provider"] == "gateway" and trace["fallback"] is False
    assert trace["tools"] == []
    assert trace["total_ms"] >= trace["first_token_ms"] >= 0
    assert "created_at" in trace


def test_trace_row_holds_no_message_text_or_ip(pg, app, model):
    model.says("He built an HTTP server with sockets.")
    request_id = app.post("/v1/chat/stream", json={"message": QUESTION}).headers["x-request-id"]
    wait_for_trace(app, request_id)
    stored = json.dumps(pg.query("select * from traces"), default=str)
    assert "secret-question-text" not in stored and "HTTP server with sockets" not in stored
    assert "testclient" not in stored and "127.0.0.1" not in stored


def test_stream_and_voice_answers_are_traced_with_their_channel(pg, app, model, monkeypatch):
    monkeypatch.setattr(settings, "vapi_secret", "s3cret")
    model.says("One.", "Two.")
    streamed = app.post("/v1/chat/stream", json={"message": "first question"})
    voiced = app.post(
        "/chat/completions",
        json={"messages": [{"role": "user", "content": "second question"}]},
        headers={"X-Vapi-Secret": "s3cret"},
    )
    assert voiced.status_code == 200
    assert wait_for_trace(app, streamed.headers["x-request-id"]).json()["channel"] == "web"
    assert wait_for_trace(app, voiced.headers["x-request-id"]).json()["channel"] == "voice"


def test_trace_after_a_fallback_says_direct(pg, app, model, direct_model):
    import httpx

    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.says("From direct.")
    request_id = app.post("/v1/chat/stream", json={"message": "question"}).headers["x-request-id"]
    trace = wait_for_trace(app, request_id).json()
    assert (trace["provider"], trace["fallback"]) == ("direct", True)


def test_failed_chats_are_saved_with_their_error_code_and_counted_in_the_status(pg, app, model):
    import httpx

    model.route.mock(return_value=httpx.Response(500, json={}))
    down = app.post("/v1/chat/stream", json={"message": "first question"})
    model.route.mock(return_value=httpx.Response(429, headers={"Retry-After": "5"}, json={}))
    limited = app.post("/v1/chat/stream", json={"message": "second question"})
    rows = {}
    for resp in (down, limited):
        request_id = resp.headers["x-request-id"]
        wait_for_trace(app, request_id)
        rows[request_id] = pg.query("select error from traces where request_id = %s", (request_id,))[0]
    assert [r["error"] for r in rows.values()] == ["model_unavailable", "rate_limited"]

    providers = app.get("/v1/status").json()["providers"]
    assert providers["errors_24h"] == {"model_unavailable": 1, "model_busy": 0, "rate_limited": 1}


def test_a_match_is_traced_by_its_files_and_not_counted_as_an_answer(pg, app, model, monkeypatch):
    monkeypatch.setattr(match_service, "retrieve", lambda query, top_k: [CONTEXT_CHUNK])
    model.says(
        json.dumps({"points": [{"point": "secret-point", "search": "sockets"}], "ask": ["secret-ask"]}),
        json.dumps({"results": [{"point": 1, "verdict": "backed", "passages": [1], "reason": "secret-reason"}]}),
    )
    sent = app.post("/v1/match/stream", json={"text": "secret-job-text"})
    assert "secret-reason" in sent.text

    trace = wait_for_trace(app, sent.headers["x-request-id"]).json()
    assert (trace["channel"], trace["provider"], trace["first_token_ms"]) == ("match", "gateway", None)
    assert [s["name"] for s in trace["stages"]] == ["read", "retrieve", "check"]
    assert trace["total_ms"] >= sum(s["ms"] for s in trace["stages"]) - 3
    assert [(c["path"], c["used"]) for c in trace["chunks"]] == [(CONTEXT_CHUNK.path, True)]
    assert "secret" not in json.dumps(pg.query("select * from traces"), default=str)

    status = app.get("/v1/status").json()
    assert status["usage"] == {"answers_24h": 0, "answers_7d": 0, "answers_total": 0}
    assert status["latency_ms"]["n"] == 0 and status["latency_ms"]["total"] == {"p50": None, "p95": None}
    assert sum(d["answers"] for d in status["history"]["answers_by_day"]) == 0
    assert sum(status["history"]["answers_by_second"]) == 0


def test_a_failed_match_is_not_a_failed_chat(pg, app, model):
    import httpx

    model.route.mock(return_value=httpx.Response(500, json={}))
    request_id = app.post("/v1/match/stream", json={"text": "Python"}).headers["x-request-id"]
    wait_for_trace(app, request_id)
    assert pg.query("select channel, error from traces") == [{"channel": "match", "error": "model_unavailable"}]
    assert set(app.get("/v1/status").json()["providers"]["errors_24h"].values()) == {0}


def test_failed_chats_do_not_count_in_the_latency(pg, app, model):
    import httpx

    model.route.mock(return_value=httpx.Response(500, json={}))
    request_id = app.post("/v1/chat/stream", json={"message": "question"}).headers["x-request-id"]
    wait_for_trace(app, request_id)
    assert app.get("/v1/status").json()["latency_ms"]["n"] == 0


def test_unknown_trace_is_404(pg, app):
    assert app.get("/v1/trace/req_nothere").status_code == 404


def test_chat_and_status_still_answer_when_postgres_is_down(model, monkeypatch):
    monkeypatch.setattr(settings, "database_url", "postgresql://diablo:diablo@127.0.0.1:1/diablo")
    monkeypatch.setattr(settings, "worker_enabled", False)
    monkeypatch.setattr(embedder, "get_embedder", lambda: None)
    monkeypatch.setattr(embedder, "get_sparse_embedder", lambda: None)
    monkeypatch.setattr(status_service, "_gateway_cache", None)
    model.says("Still here.")
    with TestClient(main.app) as app:
        chat = app.post("/v1/chat/stream", json={"message": "hello there"})
        assert chat.status_code == 200 and "Still here." in chat.text
        assert app.get(f"/v1/trace/{chat.headers['x-request-id']}").status_code == 503

        status = app.get("/v1/status")
        assert status.status_code == 200
        assert status.json()["latency_ms"]["total"] == {"p50": None, "p95": None}
        index = app.get("/v1/index/status")
        assert index.status_code == 200 and index.json()["repos"] == []


def test_status_counts_answers_tool_calls_and_webhooks(pg, app, monkeypatch):
    from tests import pg as pgdb

    tools = json.dumps(
        [{"name": "get_cp_profiles", "ok": True, "ms": 5}, {"name": "list_my_repos", "ok": False, "ms": 9}]
    )
    pgdb.query(
        "insert into traces (request_id, channel, stages, chunks, tools, created_at) values "
        "('a', 'web', '[]', '[]', %s, now()), ('b', 'web', '[]', '[]', '[]', now() - interval '3 days'), "
        "('c', 'web', '[]', '[]', %s, now() - interval '10 days')",
        (tools, tools),
    )
    pgdb.query("insert into traces (request_id, channel, stages, chunks, error) values ('d', 'web', '[]', '[]', 'x')")
    pgdb.query("insert into webhook_events (delivery_id, event) values ('w1', 'push')")
    monkeypatch.setattr(settings, "github_webhook_secret", "s")
    body = app.get("/v1/status").json()
    assert body["usage"] == {"answers_24h": 1, "answers_7d": 2, "answers_total": 3}
    assert body["tools"]["calls_7d"] == 2 and body["tools"]["ok_7d"] == 1 and body["tools"]["success_rate_7d"] == 0.5
    assert {t["name"] for t in body["tools"]["by_tool"]} == {"get_cp_profiles", "list_my_repos"}
    assert body["webhooks"]["enabled"] is True and body["webhooks"]["received_7d"] == 1
    assert body["webhooks"]["last_received_at"]


def test_status_history_has_every_day_and_every_second_group(pg, app):
    from tests import pg as pgdb

    rows = [("a", 0, 250, None), ("b", 0, 3999, None), ("c", 2, 3000, None), ("d", 20, 60000, None), ("e", 0, 900, "x")]
    for request_id, days_ago, total_ms, error in rows:
        pgdb.query(
            "insert into traces (request_id, channel, stages, chunks, total_ms, error, created_at) "
            "values (%s, 'web', '[]', '[]', %s, %s, now() - make_interval(days => %s))",
            (request_id, total_ms, error, days_ago),
        )
    history = app.get("/v1/status").json()["history"]
    by_day = history["answers_by_day"]
    assert len(by_day) == 14 and by_day == sorted(by_day, key=lambda d: d["day"])
    assert [d["answers"] for d in by_day[-3:]] == [1, 0, 2]
    assert sum(d["answers"] for d in by_day) == 3
    assert history["answers_by_second"] == [1, 0, 0, 2, 0, 0, 0, 0, 0, 0, 1]
