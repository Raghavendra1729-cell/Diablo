import httpx

from scripts.speed_check import ask, table

DONE = (
    'event: token\ndata: {"text": "Hi"}\n\n'
    'event: done\ndata: {"latency_ms": {"retrieve": 20, "first_token": null, "total": 90}}\n\n'
)


def client_for(body: str) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=body)))


def test_ask_returns_the_server_times_and_the_time_to_visible_text():
    row = ask(client_for(DONE), "http://t", "q?")
    assert row.pop("visible") >= 0
    assert row == {"retrieve": 20, "total": 90}


def test_ask_reports_an_error_event():
    assert ask(client_for('event: error\ndata: {"code": "rate_limited"}\n\n'), "http://t", "q?") == {
        "error": "rate_limited"
    }


def test_the_table_keeps_the_first_run_apart_and_skips_failed_answers():
    rows = [
        {"run": 1, "retrieve": 900},
        {"run": 2, "retrieve": 20},
        {"run": 2, "retrieve": 30},
        {"run": 3, "retrieve": 50},
        {"run": 3, "error": "rate_limited"},
    ]
    assert table(rows).splitlines()[1].split() == ["retrieve", "900", "(900-900)", "30", "(20-50)"]
