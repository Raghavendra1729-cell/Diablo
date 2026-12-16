import importlib.util
import json
from pathlib import Path

import httpx
import pytest
import respx

SPEC = importlib.util.spec_from_file_location("vapi_setup", Path(__file__).parent.parent / "scripts" / "vapi_setup.py")
vapi_setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vapi_setup)

ENV = {"VAPI_API_KEY": "key_1", "VAPI_SECRET": "s3cret", "PUBLIC_URL": "https://diablo.example.com/"}


@pytest.fixture
def env(monkeypatch):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("VAPI_ASSISTANT_ID", raising=False)


def test_payload_sends_the_secret_where_the_server_reads_it():
    payload = vapi_setup.assistant_payload("https://diablo.example.com/", "s3cret")
    assert payload["model"]["provider"] == "custom-llm"
    assert payload["model"]["url"] == "https://diablo.example.com"
    assert payload["model"]["headers"] == {"X-Vapi-Secret": "s3cret"}


def test_payload_mirrors_the_live_assistant_settings():
    payload = vapi_setup.assistant_payload("https://diablo.example.com", "s3cret")
    assert payload["firstMessage"] == (
        "Hi, I am Diablo, Raghavendra's assistant. You can ask about his projects, his live coding ratings, "
        "or book a call with him."
    )
    assert payload["endCallMessage"] == "Thanks for calling. Bye!"
    assert payload["endCallPhrases"] == ["goodbye", "bye bye", "that is all", "end the call"]
    assert payload["maxDurationSeconds"] == 600
    assert payload["silenceTimeoutSeconds"] == 30
    assert payload["backgroundDenoisingEnabled"] is True


def test_payload_has_recording_off_and_no_server_block_prompt_or_tools():
    payload = vapi_setup.assistant_payload("https://diablo.example.com", "s3cret")
    assert payload["artifactPlan"] == {"recordingEnabled": False}
    assert "server" not in payload
    assert "messages" not in payload["model"] and "tools" not in payload["model"]


@respx.mock
def test_creates_the_assistant_with_post(env, capsys):
    route = respx.post("https://api.vapi.ai/assistant").mock(return_value=httpx.Response(201, json={"id": "asst_1"}))
    vapi_setup.main()
    request = route.calls[0].request
    assert request.headers["authorization"] == "Bearer key_1"
    assert json.loads(request.content)["model"]["headers"] == {"X-Vapi-Secret": "s3cret"}
    out = capsys.readouterr().out
    assert "asst_1" in out and "s3cret" not in out


@respx.mock
def test_updates_with_patch_when_an_id_is_set(env, monkeypatch):
    monkeypatch.setenv("VAPI_ASSISTANT_ID", "asst_9")
    route = respx.patch("https://api.vapi.ai/assistant/asst_9").mock(
        return_value=httpx.Response(200, json={"id": "asst_9"})
    )
    vapi_setup.main()
    assert route.call_count == 1


@pytest.mark.parametrize("missing", list(ENV))
def test_missing_env_exits_with_a_message(env, monkeypatch, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(SystemExit) as exit_info:
        vapi_setup.main()
    assert missing in str(exit_info.value) and "s3cret" not in str(exit_info.value)


@respx.mock
def test_an_api_error_exits_without_printing_the_secret(env):
    respx.post("https://api.vapi.ai/assistant").mock(return_value=httpx.Response(401, json={}))
    with pytest.raises(SystemExit) as exit_info:
        vapi_setup.main()
    assert "s3cret" not in str(exit_info.value)
