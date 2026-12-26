"""Webhook, admin and status behaviour that does not need a database."""

import httpx
import pytest

from src.config import settings
from src.services import status_service, webhook_service

ADMIN_KEY = "k" * 32


OK_BODY = {
    "providers": [
        {"name": "sasta", "healthy": False, "last_seen": "2026-12-14T08:40:24Z"},
        {"name": "mock", "healthy": True, "last_seen": None},
    ]
}


@pytest.fixture(autouse=True)
def fresh_gateway_cache(monkeypatch):
    monkeypatch.setattr(status_service, "_gateway_cache", None)


def test_webhook_is_401_when_no_secret_is_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", "")
    body = b"{}"
    signature = "sha256=" + webhook_service.hmac.new(b"", body, "sha256").hexdigest()
    resp = client.post(
        "/webhooks/github",
        content=body,
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "d", "X-Hub-Signature-256": signature},
    )
    assert resp.status_code == 401


def test_webhook_with_a_good_signature_but_no_database_is_500(client, monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", "s")
    body = b'{"ref": "refs/heads/main", "repository": {"full_name": "me/x", "default_branch": "main"}}'
    signature = "sha256=" + webhook_service.hmac.new(b"s", body, "sha256").hexdigest()
    resp = client.post(
        "/webhooks/github",
        content=body,
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "d", "X-Hub-Signature-256": signature},
    )
    assert resp.status_code == 500


def test_admin_is_404_without_a_key_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "")
    assert client.get("/admin/jobs").status_code == 404
    assert client.post("/admin/reindex", json={"repo": "me/x"}, headers={"X-Admin-Key": "x"}).status_code == 404


def test_admin_rejects_a_wrong_key(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", ADMIN_KEY)
    assert client.get("/admin/jobs").status_code == 401
    assert client.get("/admin/jobs", headers={"X-Admin-Key": "wrong"}).status_code == 401


def no_index(monkeypatch):
    def down():
        raise ConnectionError("down")

    monkeypatch.setattr(status_service.vector_store, "repo_names", down)


def test_status_without_a_database_has_nulls_and_still_answers(client, http_mock, monkeypatch):
    no_index(monkeypatch)
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=OK_BODY))
    resp = client.get("/v1/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["index"]["repos"] is None and body["index"]["last_indexed_at"] is None
    assert body["latency_ms"]["first_token"] == {"p50": None, "p95": None}
    assert body["providers"] == {
        "gateway": {"url_configured": True, "state": "up", "providers": OK_BODY["providers"]},
        "fallbacks_24h": None,
        "errors_24h": None,
    }
    assert body["history"] == {"kept_days": 30, "answers_by_day": None, "answers_by_second": None}
    assert body["version"] == settings.git_sha
    assert body["features"] == {"booking": True, "voice": False}


def test_index_repos_counts_the_repos_in_the_vector_index(client, http_mock, monkeypatch):
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=OK_BODY))
    monkeypatch.setattr(status_service.vector_store, "repo_names", lambda: ["me/a", "me/b"])
    assert client.get("/v1/status").json()["index"]["repos"] == 2


def test_the_voice_number_is_listed_only_when_it_is_set(client, http_mock, monkeypatch):
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=OK_BODY))
    no_index(monkeypatch)
    assert "voice_number" not in client.get("/v1/status").json()["features"]
    monkeypatch.setattr(settings, "voice_number", "+1 555 0100")
    monkeypatch.setattr(status_service, "_status_cache", None)
    assert client.get("/v1/status").json()["features"]["voice_number"] == "+1 555 0100"


def test_the_live_metrics_link_is_listed_only_when_it_is_set(client, http_mock, monkeypatch):
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=OK_BODY))
    no_index(monkeypatch)
    monkeypatch.setattr(settings, "live_metrics_url", "")
    assert "live_metrics_url" not in client.get("/v1/status").json()["features"]
    monkeypatch.setattr(settings, "live_metrics_url", "https://metrics.example.com/d/1")
    monkeypatch.setattr(status_service, "_status_cache", None)
    assert client.get("/v1/status").json()["features"]["live_metrics_url"] == "https://metrics.example.com/d/1"


def test_index_status_without_a_database(client, monkeypatch):
    def no_qdrant():
        raise ConnectionError("down")

    monkeypatch.setattr(status_service.vector_store, "count", no_qdrant)
    body = client.get("/v1/index/status").json()
    assert body["repos"] == [] and body["chunks"] is None
    assert body["jobs"] == {"queued": None, "running": None, "failed": None}


def test_trace_without_a_database_is_503(client):
    assert client.get("/v1/trace/req_abc").status_code == 503


@pytest.mark.parametrize(
    "answer,state",
    [
        (httpx.Response(200, json=OK_BODY), "up"),
        (httpx.Response(503), "down"),
        (httpx.Response(404), "unknown"),
        (httpx.ConnectError("refused"), "down"),
        (httpx.ReadTimeout("slow"), "down"),
    ],
)
def test_gateway_state_comes_from_its_status_endpoint(client, http_mock, answer, state):
    route = http_mock.get("http://localhost:8100/v1/status")
    route.mock(side_effect=answer) if isinstance(answer, Exception) else route.mock(return_value=answer)
    assert client.get("/v1/status").json()["providers"]["gateway"]["state"] == state


def test_gateway_state_is_cached_for_a_few_seconds(client, http_mock):
    route = http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=OK_BODY))
    client.get("/v1/status")
    client.get("/v1/status")
    assert route.call_count == 1


def test_gateway_provider_list_passes_through_with_only_three_keys(client, http_mock):
    extra = {"providers": [{**OK_BODY["providers"][0], "latency": 5}]}
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=extra))
    gateway = client.get("/v1/status").json()["providers"]["gateway"]
    assert gateway["providers"] == [OK_BODY["providers"][0]]


@pytest.mark.parametrize(
    "body", [{"ok": True}, {"providers": "x"}, {"providers": [{"name": "a", "healthy": "yes", "last_seen": None}]}]
)
def test_gateway_status_with_a_wrong_shape_is_unknown(client, http_mock, body):
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=body))
    gateway = client.get("/v1/status").json()["providers"]["gateway"]
    assert gateway["state"] == "unknown" and gateway["providers"] is None


def test_gateway_503_is_down_with_no_providers(client, http_mock):
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(503, json=OK_BODY))
    gateway = client.get("/v1/status").json()["providers"]["gateway"]
    assert gateway["state"] == "down" and gateway["providers"] is None


def test_gateway_state_is_unknown_when_it_cannot_be_decided(client, monkeypatch):
    monkeypatch.setattr(settings, "gateway_url", "http://elsewhere.example/v1")
    assert client.get("/v1/status").json()["providers"]["gateway"]["state"] == "unknown"


def test_metrics_lists_the_webhook_counter_after_a_rejected_delivery(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", ADMIN_KEY)
    client.post("/webhooks/github", content=b"{}", headers={"X-GitHub-Event": "push"})
    metrics = client.get("/metrics", headers={"X-Admin-Key": ADMIN_KEY}).text
    assert 'diablo_webhooks_total{result="rejected"}' in metrics


def test_status_reports_voice_only_when_the_vapi_secret_is_set(client, http_mock, monkeypatch):
    http_mock.get("http://localhost:8100/v1/status").mock(return_value=httpx.Response(200, json=OK_BODY))
    monkeypatch.setattr(settings, "vapi_secret", "s3cret")
    assert client.get("/v1/status").json()["features"]["voice"] is True
