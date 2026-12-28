import json
import logging
import re

import pytest

from src.api.middleware import worth_logging
from src.logging_setup import JsonFormatter, request_id_var, setup_logging


def test_request_id_is_req_and_16_hex_chars(client):
    resp = client.get("/health")
    assert re.fullmatch(r"req_[0-9a-f]{16}", resp.headers["x-request-id"])


def test_incoming_request_id_is_never_used(client):
    for sent in ("abc-123_XYZ", "has spaces", "x" * 65, "semi;colon"):
        resp = client.get("/health", headers={"X-Request-Id": sent})
        assert re.fullmatch(r"req_[0-9a-f]{16}", resp.headers["x-request-id"]), sent


def test_two_requests_get_different_ids(client):
    assert client.get("/health").headers["x-request-id"] != client.get("/health").headers["x-request-id"]


def test_server_id_reaches_the_model_call(client, model):
    model.says("ok")
    resp = client.post(
        "/v1/chat/stream", json={"message": "What did he build?"}, headers={"X-Request-Id": "trace-me-1"}
    )
    assert model.headers[0]["x-request-id"] == resp.headers["x-request-id"] != "trace-me-1"


def test_access_log_has_request_id_and_no_message_text(client, model, caplog):
    model.says("ok")
    with caplog.at_level(logging.INFO, logger="src.api.middleware"):
        client.post("/v1/chat/stream", json={"message": "secret question text"}, headers={"X-Request-Id": "log-1"})
    record = next(r for r in caplog.records if r.name == "src.api.middleware")
    line = json.loads(JsonFormatter().format(record))
    assert line["client_request_id"] == "log-1"
    assert line["request_id"] != "log-1"
    assert (line["method"], line["path"], line["status"]) == ("POST", "/v1/chat/stream", 200)
    assert isinstance(line["ms"], int)
    assert "secret question text" not in json.dumps(line)
    assert "testclient" not in json.dumps(line)


def test_a_good_probe_writes_no_line_but_other_requests_do(client, caplog):
    with caplog.at_level(logging.INFO, logger="src.api.middleware"):
        assert client.get("/health").status_code == 200
        client.get("/v1/trace/req_unknown")
    assert [r.path for r in caplog.records if r.name == "src.api.middleware"] == ["/v1/trace/req_unknown"]


@pytest.mark.parametrize("path", ["/health", "/ready", "/metrics"])
def test_a_failing_or_slow_probe_is_logged(path):
    assert not worth_logging(path, 200, 0.01)
    assert worth_logging(path, 503, 0.01)
    assert worth_logging(path, 200, 1.5)


@pytest.fixture
def set_up_logging():
    root = logging.getLogger()
    handlers, level, access = root.handlers, root.level, logging.getLogger("uvicorn.access").disabled
    yield setup_logging
    root.handlers = handlers
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = access


def test_http_client_libraries_only_log_warnings(set_up_logging):
    set_up_logging("INFO")
    assert logging.getLogger().level == logging.INFO
    for name in ("httpx", "httpcore", "openai"):
        assert logging.getLogger(name).getEffectiveLevel() == logging.WARNING


def test_the_log_at_debug_level_holds_no_text_of_a_visitor(client, model, set_up_logging, capsys):
    model.says("ok")
    set_up_logging("DEBUG")
    client.post("/v1/chat/stream", json={"message": "secret question text"})
    log = capsys.readouterr().err
    assert '"level": "DEBUG"' in log
    assert "secret question text" not in log


def test_json_formatter_fields_and_extras():
    token = request_id_var.set("req_12345678")
    try:
        record = logging.LogRecord("some.logger", logging.WARNING, __file__, 1, "hello %s", ("world",), None)
        record.cache_hit = True
        line = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert line["msg"] == "hello world"
    assert line["level"] == "WARNING"
    assert line["logger"] == "some.logger"
    assert line["request_id"] == "req_12345678"
    assert line["cache_hit"] is True
    assert line["ts"].endswith("+00:00")
