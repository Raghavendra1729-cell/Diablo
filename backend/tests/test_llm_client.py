import asyncio
import httpx
import pytest
from prometheus_client import REGISTRY

from src.api.deps import hash_visitor
from src.config import settings
from src.llm import llm_client
from src.llm.llm_client import CallContext, ModelBusy, ModelUnavailable, RateLimited, complete_chat, stream_chat
from tests.conftest import FAKE_GATEWAY_KEY, sse_body

MESSAGES = [{"role": "user", "content": "hello"}]
VISITOR = hash_visitor("203.0.113.9")


def ctx() -> CallContext:
    return CallContext(request_id="req_abcd1234", visitor_id=VISITOR, channel="web")


def ask(context: CallContext | None = None, alias: str = "main") -> str:
    return asyncio.run(complete_chat(alias, MESSAGES, ctx=context or ctx(), max_tokens=20, temperature=0.1))


def fallbacks() -> float:
    return REGISTRY.get_sample_value("diablo_llm_fallback_total")


class StallingBody(httpx.AsyncByteStream):
    """Sends headers at once, then no body for a long time."""

    async def __aiter__(self):
        await asyncio.sleep(30)
        yield b""


def test_gateway_success_streams_the_text(model, direct_model):
    model.says("Hello there, friend.")
    context = ctx()
    assert ask(context) == "Hello there, friend."
    assert (context.provider, context.fallback) == ("gateway", False)
    assert direct_model.route.call_count == 0


def test_finish_reason_is_kept_on_the_context(model):
    model.says("done", ("cut of", "length"))
    first, second = ctx(), ctx()
    ask(first)
    ask(second)
    assert (first.finish_reason, second.finish_reason) == ("stop", "length")


def test_deltas_arrive_one_by_one(model):
    model.says("one two three")

    async def collect():
        return [d async for d in stream_chat("main", MESSAGES, ctx=ctx(), max_tokens=5, temperature=0)]

    deltas = asyncio.run(collect())
    assert len(deltas) > 1
    assert "".join(deltas) == "one two three"


def test_gateway_request_carries_id_key_alias_and_hashed_user(model):
    model.says("ok")
    ask(alias="small")
    request_body, headers = model.requests[0], model.headers[0]
    assert headers["x-request-id"] == "req_abcd1234"
    assert headers["authorization"] == f"Bearer {FAKE_GATEWAY_KEY}"
    assert request_body["model"] == "small"
    assert request_body["user"] == VISITOR
    assert request_body["stream"] is True
    assert "203.0.113.9" not in model.raw[0].decode()
    assert "response_format" not in request_body


def test_connect_error_falls_back_and_is_counted(model, direct_model):
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.says("From direct.")
    before = fallbacks()
    context = ctx()
    assert ask(context) == "From direct."
    assert fallbacks() == before + 1
    assert (context.provider, context.fallback) == ("direct", True)


def test_direct_request_uses_the_configured_model_and_hf_token(model, direct_model):
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.says("ok")
    ask(alias="small")
    assert direct_model.requests[0]["model"] == settings.direct_models["small"]
    assert direct_model.headers[0]["authorization"] == "Bearer hf_test_token"
    assert "x-request-id" not in direct_model.headers[0]
    assert "user" not in direct_model.requests[0]


@pytest.mark.parametrize("status", [500, 502, 503])
def test_gateway_5xx_falls_back(model, direct_model, status):
    model.route.mock(return_value=httpx.Response(status, json={}))
    direct_model.says("From direct.")
    before = fallbacks()
    assert ask() == "From direct."
    assert fallbacks() == before + 1


def test_gateway_429_raises_rate_limited_and_never_calls_direct(model, direct_model):
    model.route.mock(return_value=httpx.Response(429, headers={"Retry-After": "17"}, json={}))
    before = fallbacks()
    with pytest.raises(RateLimited) as caught:
        ask()
    assert caught.value.retry_after == 17
    assert direct_model.route.call_count == 0
    assert fallbacks() == before


def test_429_without_retry_after_header_defaults_to_30(model):
    model.route.mock(return_value=httpx.Response(429, json={}))
    with pytest.raises(RateLimited) as caught:
        ask()
    assert caught.value.retry_after == 30


@pytest.mark.parametrize(
    "body,reason",
    [
        ({"error": {"code": "budget_exceeded", "message": "daily budget spent"}}, "budget_exceeded"),
        ({"error": {"code": "user_rate_limit_exceeded"}}, "user_rate_limit_exceeded"),
        ({}, "rate_limit_exceeded"),
    ],
)
def test_429_reason_comes_from_the_gateway_error_code(model, body, reason):
    model.route.mock(return_value=httpx.Response(429, headers={"Retry-After": "40000"}, json=body))
    with pytest.raises(RateLimited) as caught:
        ask()
    assert caught.value.reason == reason


def test_limit_messages_fit_each_reason():
    from src.api.errors import rate_limit_message

    assert rate_limit_message(40000, "budget_exceeded") == (
        "Diablo has used up its model budget for today. Try again in about 11 hours."
    )
    assert (
        rate_limit_message(5, "user_rate_limit_exceeded")
        == "You are sending messages too fast. Try again in 5 seconds."
    )
    assert rate_limit_message(600) == "Too many requests. Try again in about 10 minutes."


def test_gateway_400_does_not_fall_back(model, direct_model):
    model.route.mock(return_value=httpx.Response(400, json={}))
    with pytest.raises(ModelUnavailable):
        ask()
    assert direct_model.route.call_count == 0


def test_no_first_chunk_in_time_falls_back(model, direct_model, monkeypatch):
    monkeypatch.setattr(settings, "gateway_first_token_timeout_s", 0.3)
    model.route.mock(
        return_value=httpx.Response(200, stream=StallingBody(), headers={"content-type": "text/event-stream"})
    )
    direct_model.says("From direct.")
    before = fallbacks()
    assert ask() == "From direct."
    assert fallbacks() == before + 1


class RoleThenStall(httpx.AsyncByteStream):
    """A role-only first frame, then nothing."""

    async def __aiter__(self):
        yield b'data: {"id":"x","object":"chat.completion.chunk","created":0,"model":"m","choices":[{"index":0,"delta":{"role":"assistant"},"finish_reason":null}]}\n\n'
        await asyncio.sleep(30)
        yield b""


def test_role_only_frame_does_not_stop_the_first_token_timeout(model, direct_model, monkeypatch):
    monkeypatch.setattr(settings, "gateway_first_token_timeout_s", 0.1)
    model.route.mock(
        return_value=httpx.Response(200, stream=RoleThenStall(), headers={"content-type": "text/event-stream"})
    )
    direct_model.says("From direct.")
    before = fallbacks()
    assert ask() == "From direct."
    assert fallbacks() == before + 1


def test_gateway_stream_with_no_text_falls_back(model, direct_model):
    model.says("")
    direct_model.says("From direct.")
    assert ask() == "From direct."


def test_direct_stream_with_no_text_is_unavailable(model, direct_model):
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.says("")
    with pytest.raises(ModelUnavailable):
        ask()


def test_direct_failure_is_logged_with_its_status_and_message(model, direct_model, caplog):
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.route.mock(return_value=httpx.Response(400, json={"error": {"message": "model_not_supported"}}))
    with caplog.at_level("WARNING"), pytest.raises(ModelUnavailable):
        ask()
    record = next(r for r in caplog.records if r.getMessage() == "direct provider failed")
    assert record.reason == "http 400 model_not_supported"
    assert "hf_test_token" not in caplog.text + record.reason


def test_no_first_chunk_in_time_without_a_fallback_is_busy_not_unavailable(model, monkeypatch):
    monkeypatch.setattr(settings, "gateway_first_token_timeout_s", 0.3)
    monkeypatch.setattr(settings, "model_busy_retry_after_s", 25)
    model.route.mock(
        return_value=httpx.Response(200, stream=StallingBody(), headers={"content-type": "text/event-stream"})
    )
    with pytest.raises(ModelBusy) as caught:
        ask()
    assert caught.value.retry_after == 25
    assert model.route.call_count == 1


def test_a_gateway_that_answers_with_no_text_is_unavailable_not_busy(model):
    model.says("")
    with pytest.raises(ModelUnavailable):
        ask()


def test_gateway_down_without_hf_token_is_unavailable(model):
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(ModelUnavailable):
        ask()


def test_direct_provider_failure_is_unavailable(model, direct_model):
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.route.mock(return_value=httpx.Response(500, json={}))
    with pytest.raises(ModelUnavailable):
        ask()


def test_fallback_cap_is_enforced_per_minute(model, direct_model, monkeypatch):
    monkeypatch.setattr(settings, "fallback_max_per_minute", 2)
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.route.mock(
        return_value=httpx.Response(200, content=sse_body("ok").encode(), headers={"content-type": "text/event-stream"})
    )
    assert ask() == "ok"
    assert ask() == "ok"
    with pytest.raises(ModelUnavailable):
        ask()
    assert direct_model.route.call_count == 2


def test_old_fallbacks_stop_counting_after_a_minute(model, direct_model, monkeypatch):
    monkeypatch.setattr(settings, "fallback_max_per_minute", 1)
    llm_client._fallback_times.append(llm_client.time.monotonic() - 61)
    model.route.mock(side_effect=httpx.ConnectError("refused"))
    direct_model.says("ok")
    assert ask() == "ok"


def test_connection_dropped_before_the_first_chunk_falls_back(model, direct_model):
    class DroppedBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            raise httpx.ReadError("connection dropped")
            yield b""

    model.route.mock(
        return_value=httpx.Response(200, stream=DroppedBody(), headers={"content-type": "text/event-stream"})
    )
    direct_model.says("From direct.")
    assert ask() == "From direct."


def test_no_fallback_after_the_first_text_was_sent(model, direct_model):
    class BrokenBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            events = sse_body("partial text").split("\n\n")
            yield "\n\n".join(events[:3]).encode() + b"\n\n"
            raise httpx.ReadError("connection dropped")

    model.route.mock(
        return_value=httpx.Response(200, stream=BrokenBody(), headers={"content-type": "text/event-stream"})
    )
    direct_model.says("should not be used")
    seen = []

    async def collect():
        async for delta in stream_chat("main", MESSAGES, ctx=ctx(), max_tokens=5, temperature=0):
            seen.append(delta)

    with pytest.raises(ModelUnavailable):
        asyncio.run(collect())
    assert seen
    assert direct_model.route.call_count == 0


def test_an_empty_gateway_url_goes_straight_to_the_direct_provider(model, direct_model, monkeypatch):
    monkeypatch.setattr(settings, "gateway_url", "")
    direct_model.says("From direct.")
    context = ctx()
    assert ask(context) == "From direct."
    assert model.calls == 0
    assert context.provider == "direct"


def test_no_gateway_and_no_hf_token_is_unavailable(model, monkeypatch):
    monkeypatch.setattr(settings, "gateway_url", "")
    monkeypatch.setattr(settings, "hf_token", "")
    with pytest.raises(ModelUnavailable):
        ask()
    assert model.calls == 0


def test_gateway_url_set_empty_is_kept_empty_and_unset_is_the_local_gateway(monkeypatch):
    from src.config import load_settings

    monkeypatch.setenv("GATEWAY_URL", "")
    assert load_settings().gateway_url == ""
    monkeypatch.delenv("GATEWAY_URL")
    assert load_settings().gateway_url == "http://localhost:8100/v1"
