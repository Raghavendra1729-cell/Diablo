import pytest

from src.api import health
from src.config import settings


@pytest.fixture
def postgres(monkeypatch):
    state = {"up": True}

    async def check():
        return state["up"]

    monkeypatch.setattr(health, "check_postgres", check)
    return state


def test_ready_when_qdrant_has_chunks_and_postgres_answers(client, monkeypatch, postgres):
    monkeypatch.setattr(health, "check_collection_ready", lambda: (True, 5))
    resp = client.get("/ready")
    assert resp.status_code == 200
    assert resp.json() == {
        "ready": True,
        "checks": {"qdrant": True, "postgres": True, "chunks": 5},
        "features": {"booking": True, "model_direct_fallback": False},
    }


def test_not_ready_when_the_collection_is_missing(client, monkeypatch, postgres):
    monkeypatch.setattr(health, "check_collection_ready", lambda: (False, 0))
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.json()["ready"] is False
    assert resp.json()["checks"] == {"qdrant": False, "postgres": True, "chunks": 0}


def test_not_ready_when_the_collection_is_empty(client, monkeypatch, postgres):
    monkeypatch.setattr(health, "check_collection_ready", lambda: (True, 0))
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.json()["checks"]["chunks"] == 0


def test_not_ready_when_qdrant_does_not_answer(client, monkeypatch, postgres):
    def down():
        raise ConnectionError("refused")

    monkeypatch.setattr(health, "check_collection_ready", down)
    assert client.get("/ready").status_code == 503


def test_not_ready_when_postgres_is_down(client, monkeypatch, postgres):
    monkeypatch.setattr(health, "check_collection_ready", lambda: (True, 5))
    postgres["up"] = False
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.json()["checks"]["postgres"] is False


def test_ready_reports_features(client, monkeypatch, postgres):
    monkeypatch.setattr(health, "check_collection_ready", lambda: (True, 1))
    monkeypatch.setattr(settings, "cal_api_key", "")
    monkeypatch.setattr(settings, "hf_token", "hf_x")
    assert client.get("/ready").json()["features"] == {"booking": False, "model_direct_fallback": True}


def test_metrics_endpoint_lists_the_fallback_counter(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "")
    assert "diablo_llm_fallback_total" in client.get("/metrics").text


def test_metrics_needs_the_admin_key_when_one_is_set(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "adminkey")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"X-Admin-Key": "wrong"}).status_code == 401
    ok = client.get("/metrics", headers={"X-Admin-Key": "adminkey"})
    assert ok.status_code == 200 and "diablo_llm_fallback_total" in ok.text


def test_validate_env_never_raises(monkeypatch):
    from src.config import validate_env

    for name in ("cal_api_key", "hf_token", "gateway_key", "admin_key", "github_webhook_secret"):
        monkeypatch.setattr(settings, name, "")
    validate_env()
