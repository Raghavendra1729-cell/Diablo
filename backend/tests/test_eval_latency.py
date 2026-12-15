import httpx

from eval.latency import ask, run, summarize

OK = 'event: token\ndata: {"text": "Hi"}\n\nevent: token\ndata: {"text": " there"}\n\nevent: done\ndata: {"latency_ms": 5}\n\n'
ERR = 'event: error\ndata: {"code": "rate_limited", "retry_after": 7}\n\n'


def client_for(bodies: list[str]) -> httpx.Client:
    seen = iter(bodies)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=next(seen), headers={"content-type": "text/event-stream"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_ask_records_first_token():
    row = ask(client_for([OK]), "http://t", "q?", "new")
    assert row["error"] is None
    assert row["ttft_s"] is not None and row["ttft_s"] <= row["total_s"]
    assert row["question"] == "q?" and row["pass"] == "new"


def test_ask_records_error_event():
    row = ask(client_for([ERR]), "http://t", "q?", "new")
    assert row["ttft_s"] is None
    assert row["error"] == {"code": "rate_limited", "retry_after": 7}


def test_ask_records_http_status():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(502)))
    assert ask(client, "http://t", "q?", "new")["error"]["code"] == "http_502"


def test_summarize_median_max_and_counts():
    rows = [{"pass": "new", "ttft_s": t, "error": None} for t in (1.0, 3.0, 2.0)]
    rows.append({"pass": "new", "ttft_s": None, "error": {"code": "x"}})
    rows.append({"pass": "repeat", "ttft_s": 0.5, "error": None})
    rows.append({"pass": "repeat", "ttft_s": 1.5, "error": None})
    out = summarize(rows)
    assert out["new"] == {"median_ttft_s": 2.0, "max_ttft_s": 3.0, "answered": 3, "errored": 1}
    assert out["repeat"]["median_ttft_s"] == 1.0 and out["repeat"]["max_ttft_s"] == 1.5


def test_summarize_with_nothing_answered():
    assert summarize([])["new"] == {"median_ttft_s": None, "max_ttft_s": None, "answered": 0, "errored": 0}


def test_run_order_and_pause():
    pauses = []
    rows = run(client_for([OK] * 4), "http://t", ["a", "b"], 13, sleep=pauses.append)
    assert [(r["pass"], r["question"]) for r in rows] == [("new", "a"), ("new", "b"), ("repeat", "a"), ("repeat", "b")]
    assert pauses == [13, 13, 13]
