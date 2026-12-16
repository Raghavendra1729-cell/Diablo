import pytest

from src.api import health
from src.config import settings

ADMIN_KEY = "k" * 32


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


def test_metrics_is_off_without_an_admin_key(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "")
    assert client.get("/metrics").status_code == 404


def test_metrics_needs_the_admin_key_when_one_is_set(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", ADMIN_KEY)
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"X-Admin-Key": "wrong"}).status_code == 401
    ok = client.get("/metrics", headers={"X-Admin-Key": ADMIN_KEY})
    assert ok.status_code == 200 and "diablo_llm_fallback_total" in ok.text


def test_metrics_takes_the_key_as_a_bearer_token(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", ADMIN_KEY)
    assert client.get("/metrics", headers={"Authorization": f"Bearer {ADMIN_KEY}"}).status_code == 200
    assert client.get("/metrics", headers={"Authorization": f"bearer {ADMIN_KEY}"}).status_code == 200
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/metrics", headers={"Authorization": ADMIN_KEY}).status_code == 401
    assert client.get("/metrics", headers={"Authorization": f"Basic {ADMIN_KEY}"}).status_code == 401
    assert client.get("/admin/jobs", headers={"Authorization": "Bearer wrong"}).status_code == 401


METRICS_TOKEN = "m" * 32


def test_metrics_token_opens_only_metrics(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", ADMIN_KEY)
    monkeypatch.setattr(settings, "metrics_token", METRICS_TOKEN)
    bearer = {"Authorization": f"Bearer {METRICS_TOKEN}"}
    assert client.get("/metrics", headers=bearer).status_code == 200
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/metrics", headers={"X-Admin-Key": METRICS_TOKEN}).status_code == 401
    assert client.get("/admin/jobs", headers=bearer).status_code == 401
    assert client.get("/admin/jobs", headers={"X-Admin-Key": METRICS_TOKEN}).status_code == 401
    # the admin key still opens /metrics (/admin with it is covered in test_push_index_unit)
    assert client.get("/metrics", headers={"Authorization": f"Bearer {ADMIN_KEY}"}).status_code == 200


def test_metrics_token_works_when_there_is_no_admin_key_but_admin_stays_off(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "")
    monkeypatch.setattr(settings, "metrics_token", METRICS_TOKEN)
    bearer = {"Authorization": f"Bearer {METRICS_TOKEN}"}
    assert client.get("/metrics", headers=bearer).status_code == 200
    assert client.get("/metrics").status_code == 401
    assert client.get("/admin/jobs", headers=bearer).status_code == 404


def test_a_short_metrics_token_is_ignored(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", ADMIN_KEY)
    monkeypatch.setattr(settings, "metrics_token", "m" * 31)
    assert client.get("/metrics", headers={"Authorization": f"Bearer {'m' * 31}"}).status_code == 401
    monkeypatch.setattr(settings, "admin_key", "")
    assert client.get("/metrics", headers={"Authorization": f"Bearer {'m' * 31}"}).status_code == 404


@pytest.mark.parametrize("key", ["short", "k" * 31])
def test_a_short_admin_key_turns_admin_and_metrics_off(client, monkeypatch, key):
    monkeypatch.setattr(settings, "admin_key", key)
    assert client.get("/metrics", headers={"X-Admin-Key": key}).status_code == 404
    assert client.get("/admin/jobs", headers={"X-Admin-Key": key}).status_code == 404
    assert client.get("/metrics", headers={"Authorization": f"Bearer {key}"}).status_code == 404


def test_a_short_admin_key_is_warned_about_once(monkeypatch, caplog):
    from src.config import validate_env

    monkeypatch.setattr(settings, "admin_key", "short")
    with caplog.at_level("WARNING"):
        validate_env()
    assert [r.getMessage() for r in caplog.records if "ADMIN_KEY" in r.getMessage()] == [
        "ADMIN_KEY is shorter than 32 characters: admin endpoints are off"
    ]


def test_validate_env_never_raises(monkeypatch):
    from src.config import validate_env

    for name in ("cal_api_key", "hf_token", "gateway_key", "admin_key", "github_webhook_secret"):
        monkeypatch.setattr(settings, name, "")
    validate_env()


def test_booking_is_off_everywhere_without_a_numeric_event_type(client, monkeypatch, postgres):
    from src.prompts.prompt_templates import build_system_prompt
    from src.tools.tool_executor import available_tools

    monkeypatch.setattr(health, "check_collection_ready", lambda: (True, 1))
    monkeypatch.setattr(settings, "cal_event_type_id", "")
    assert client.get("/ready").json()["features"]["booking"] is False
    assert client.get("/v1/status").json()["features"]["booking"] is False
    assert "book_meeting" not in [t.name for t in available_tools("web")]
    assert "Meetings cannot be booked here." in build_system_prompt("web")


def test_status_shows_the_gateway_off_when_its_url_is_empty(client, monkeypatch):
    from src.services import status_service

    monkeypatch.setattr(status_service, "_gateway_cache", None)
    monkeypatch.setattr(settings, "gateway_url", "")
    gateway = client.get("/v1/status").json()["providers"]["gateway"]
    assert gateway == {"url_configured": False, "state": "off", "providers": None}


def test_status_requests_at_the_same_time_build_it_once(monkeypatch):
    import asyncio

    from src.services import status_service

    builds = []

    async def build():
        builds.append(1)
        await asyncio.sleep(0.01)
        return {"version": "x"}

    monkeypatch.setattr(status_service, "_build_status", build)

    async def ten():
        return await asyncio.gather(*(status_service.status() for _ in range(10)))

    assert asyncio.run(ten()) == [{"version": "x"}] * 10
    assert builds == [1]
