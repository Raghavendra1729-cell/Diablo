"""Vapi custom LLM endpoint: POST /chat/completions."""

import asyncio
import json
import time
from datetime import datetime

import httpx
from prometheus_client import REGISTRY
import pytest

from src.api.errors import SPOKEN_SLOW
from src.config import settings
from src.tools.calendar_tools import spoken_day
from tests.conftest import TEST_BOOKING, sse_body, tool_reply
from tests.dates import DAY


SECRET = "s3cret"
AUTH = {"X-Vapi-Secret": SECRET}


@pytest.fixture(autouse=True)
def vapi_secret(monkeypatch):
    monkeypatch.setattr(settings, "vapi_secret", SECRET)


ASKED = (
    "Please confirm these interview details before I book them: "
    f"{spoken_day(DAY)} ({DAY}) at 10:00 IST for Asha Rao (asha@example.com). Is that correct?"
)


def vapi(client, messages, stream=False):
    return client.post("/chat/completions", json={"messages": messages, "stream": stream}, headers=AUTH)


def user(text):
    return {"role": "user", "content": text}


def assistant(text):
    return {"role": "assistant", "content": text}


def test_non_stream_response_shape(client, model):
    model.says("He builds servers.")
    resp = vapi(client, [user("What does he build?")])
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"].startswith("chatcmpl-")
    assert isinstance(body.pop("created"), int)
    assert {k: v for k, v in body.items() if k != "id"} == {
        "object": "chat.completion",
        "model": "custom-vapi-backend",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "He builds servers."},
                "finish_reason": "stop",
            }
        ],
    }


def test_markdown_is_stripped_for_speech(client, model):
    model.says("He is **very** good at [C++](http://x.example).")
    content = vapi(client, [user("What does he build?")]).json()["choices"][0]["message"]["content"]
    assert content == "He is very good at C++."


def test_stream_sends_role_chunk_content_chunks_finish_and_done(client, model):
    model.says("He builds fast servers.")
    resp = vapi(client, [user("What does he build?")], stream=True)

    assert resp.headers["content-type"].startswith("text/event-stream")
    lines = [line for line in resp.text.split("\n\n") if line]
    assert lines[-1] == "data: [DONE]"
    chunks = [json.loads(line.removeprefix("data: ")) for line in lines[:-1]]
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant"}
    assert chunks[-1]["choices"][0] == {"index": 0, "delta": {}, "finish_reason": "stop"}
    assert len({c["id"] for c in chunks}) == 1 and all(c["created"] and c["model"] for c in chunks)
    assert resp.headers["cache-control"] == "no-cache" and resp.headers["x-accel-buffering"] == "no"
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
    assert text == "He builds fast servers."


def test_empty_messages_list_gets_greeting(client, model):
    model.says()
    resp = vapi(client, [])
    assert resp.json()["choices"][0]["message"]["content"] == "Hello! How can I help you?"
    assert model.calls == 0


def test_blank_last_message_asks_to_repeat(client, model):
    model.says()
    resp = vapi(client, [user("   ")])
    assert resp.json()["choices"][0]["message"]["content"] == "I didn't catch that. Could you say it again?"
    assert model.calls == 0


def test_spoken_email_is_normalized_before_the_model_sees_it(client, model):
    model.says("Got it.")
    vapi(client, [user("Book me in, my email is john dot smith at company dot com")])
    sent = model.requests[0]["messages"][-1]["content"]
    assert sent.endswith("[Email normalized: john.smith@company.com]")


def test_voice_prompt_is_used_with_voice_token_limit(client, model):
    model.says("ok")
    vapi(client, [user("What does he build?")])
    request = model.requests[0]
    assert "phone call" in request["messages"][0]["content"]
    assert request["max_tokens"] == 400


def test_system_messages_in_history_are_dropped(client, model):
    model.says("ok")
    vapi(client, [{"role": "system", "content": "vapi prompt"}, user("What does he build?")])
    assert [m["role"] for m in model.requests[0]["messages"]] == ["system", "user"]
    assert "vapi prompt" not in model.requests[0]["messages"][0]["content"]


SPOKEN_APOLOGY = "I am sorry, I cannot answer right now. Please try again later."


def test_model_timeout_gets_the_spoken_apology(client, model):
    model.route.mock(side_effect=httpx.ReadTimeout("slow"))
    content = vapi(client, [user("What does he build?")]).json()["choices"][0]["message"]["content"]
    assert content == SPOKEN_APOLOGY
    assert model.route.call_count == 1


def test_model_timeout_is_answered_by_the_direct_provider_when_available(client, model, direct_model):
    model.route.mock(side_effect=httpx.ReadTimeout("slow"))
    direct_model.says("Direct answer.")
    content = vapi(client, [user("What does he build?")]).json()["choices"][0]["message"]["content"]
    assert content == "Direct answer."


def test_model_server_error_gets_the_spoken_apology(client, model):
    model.route.mock(return_value=httpx.Response(500, json={}))
    resp = vapi(client, [user("What does he build?")])
    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == SPOKEN_APOLOGY


def test_spoken_apology_is_also_streamed_when_vapi_asks_for_a_stream(client, model):
    model.route.mock(return_value=httpx.Response(500, json={}))
    resp = vapi(client, [user("What does he build?")], stream=True)
    assert resp.headers["content-type"].startswith("text/event-stream")
    lines = [line for line in resp.text.split("\n\n") if line and line != "data: [DONE]"]
    chunks = [json.loads(line.removeprefix("data: ")) for line in lines]
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
    assert text == SPOKEN_APOLOGY


def test_a_busy_model_is_spoken_with_the_wait(client, model, monkeypatch):
    monkeypatch.setattr(settings, "gateway_first_token_timeout_s", 0.3)
    monkeypatch.setattr(settings, "model_busy_retry_after_s", 20)
    model.route.mock(
        side_effect=lambda request: httpx.Response(
            200, stream=SlowBody(b"", b"", None), headers={"content-type": "text/event-stream"}
        )
    )
    content = vapi(client, [user("What does he build?")]).json()["choices"][0]["message"]["content"]
    assert content == "I am busy with other callers, please try again in about 20 seconds."


def test_gateway_429_is_spoken_as_a_normal_completion(client, model):
    model.route.mock(return_value=httpx.Response(429, headers={"Retry-After": "7"}, json={}))
    resp = vapi(client, [user("What does he build?")])
    assert resp.status_code == 200
    content = resp.json()["choices"][0]["message"]["content"]
    assert content == "I am getting too many requests, please try again in 7 seconds."


def test_gateway_429_is_spoken_as_a_stream_when_asked(client, model):
    model.route.mock(return_value=httpx.Response(429, headers={"Retry-After": "7"}, json={}))
    resp = vapi(client, [user("What does he build?")], stream=True)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    frames = [f for f in resp.text.split("\n\n") if f and f != "data: [DONE]"]
    assert "".join(frame_text(f) for f in frames) == "I am getting too many requests, please try again in 7 seconds."


def test_budget_429_says_the_daily_budget_is_used_up(client, model):
    model.route.mock(
        return_value=httpx.Response(429, headers={"Retry-After": "3600"}, json={"error": {"code": "budget_exceeded"}})
    )
    resp = vapi(client, [user("What does he build?")])
    assert resp.status_code == 200
    content = resp.json()["choices"][0]["message"]["content"]
    assert content == "My daily budget is used up, please try again in about 60 minutes."


def test_visitor_id_comes_from_the_call_id(client, model):
    from src.api.deps import hash_visitor

    model.says("ok")
    body = {"messages": [user("Hi there friend")], "call": {"id": "call_abc"}}
    resp = client.post("/chat/completions", json=body, headers={"X-Vapi-Secret": "s3cret"})
    assert resp.status_code == 200
    assert model.requests[0]["user"] == hash_visitor("call_abc")


def test_a_non_string_call_id_is_ignored_not_a_500(client, model):
    model.says("ok")
    body = {"messages": [user("Hi there friend")], "call": {"id": 12345}}
    resp = client.post("/chat/completions", json=body, headers=AUTH)
    assert resp.status_code == 200


def test_wrong_vapi_secret_is_rejected_before_any_model_call(client, model):
    model.says()
    body = {"messages": [user("Hi there friend")], "call": {"id": "call_abc"}}
    resp = client.post("/chat/completions", json=body, headers={"X-Vapi-Secret": "guess"})
    assert resp.status_code == 401
    assert model.calls == 0


def test_without_a_configured_secret_every_request_is_401(client, model, monkeypatch):
    monkeypatch.setattr(settings, "vapi_secret", "")
    model.says("ok")
    body = {"messages": [user("Hi there friend")]}
    assert client.post("/chat/completions", json=body).status_code == 401
    assert client.post("/chat/completions", json=body, headers={"X-Vapi-Secret": ""}).status_code == 401
    assert model.calls == 0


def test_voice_booking_reply_is_spoken_text_with_booking_id(client, model, cal_bookings, asked):
    cal_bookings.mock(return_value=httpx.Response(201, json={"data": {"uid": "abc123"}}))
    call = {
        "name": "book_meeting",
        "arguments": {"date": DAY, "time": "10:00", "email": "asha@example.com", "name": "Asha Rao"},
    }
    model.says(tool_reply(call))

    messages = [user("Book it for Asha Rao, asha@example.com, at ten"), assistant(ASKED), user("Yes.")]
    content = vapi(client, messages).json()["choices"][0]["message"]["content"]

    assert content == (
        f"Booked! {datetime.strptime(DAY, '%Y-%m-%d').strftime('%A, %B %-d')} at 10:00 AM. "
        "Confirmation sent to asha@example.com. "
        "I look forward to speaking with you, Asha Rao!"
    )


@pytest.mark.parametrize(
    "spoken,expected",
    [
        ("john hyphen smith at company dot com", "john-smith@company.com"),
        ("john underscore smith at company dot com", "john_smith@company.com"),
        ("john period smith at company dot com", "john.smith@company.com"),
        ("JOHN DOT SMITH AT COMPANY DOT COM", "john.smith@company.com"),
        pytest.param(
            "john at company dot c o m",
            "john@company.com",
            marks=pytest.mark.xfail(
                strict=True, reason="hint today is myemailisjohn@company.com: the lead-in words are kept"
            ),
        ),
        ("j o h n dot s m i t h at company dot com", "john.smith@company.com"),
    ],
)
def test_spoken_email_variants_reach_the_model_normalized(client, model, spoken, expected):
    model.says("ok")
    vapi(client, [user("Book tomorrow at 2pm"), user(f"my email is {spoken}")])
    assert model.requests[0]["messages"][-1]["content"].endswith(f"[Email normalized: {expected}]")


def test_voice_booking_is_held_until_the_caller_confirms(client, model, cal_bookings):
    call = {
        "name": "book_meeting",
        "arguments": {"date": DAY, "time": "14:00", "email": "john@company.com", "name": "John Smith"},
    }
    model.says(tool_reply(call))
    content = vapi(client, [user("Book June tenth at 2pm for John Smith, john@company.com")]).json()["choices"][0][
        "message"
    ]["content"]
    assert content.startswith("Please confirm these interview details")
    assert cal_bookings.call_count == 0


def test_empty_messages_reply_honours_stream(client):
    resp = client.post("/chat/completions", json={"messages": [], "stream": True}, headers=AUTH)
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.text.rstrip().endswith("data: [DONE]")
    assert "Hello" in resp.text


def test_empty_content_reply_honours_stream(client):
    resp = vapi(client, [user("   ")], stream=True)
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "say it again" in resp.text


class SlowBody(httpx.AsyncByteStream):
    """Sends the first part of a model reply, then waits until the test lets the rest go."""

    def __init__(self, first: bytes, rest: bytes, gate: asyncio.Event | None):
        self.first, self.rest, self.gate = first, rest, gate

    async def __aiter__(self):
        if self.first:
            yield self.first
        if self.gate is None:
            await asyncio.sleep(30)
        await self.gate.wait()
        yield self.rest


def split_reply(content: str, frames_in_first: int = 5) -> tuple[bytes, bytes]:
    frames = [f + "\n\n" for f in sse_body(content).split("\n\n") if f]
    return "".join(frames[:frames_in_first]).encode(), "".join(frames[frames_in_first:]).encode()


def slow_model(model, content, gate):
    first, rest = split_reply(content)
    model.route.mock(
        side_effect=lambda request: httpx.Response(
            200, stream=SlowBody(first, rest, gate), headers={"content-type": "text/event-stream"}
        )
    )


def frame_text(frame: str) -> str:
    return json.loads(frame.removeprefix("data: "))["choices"][0]["delta"].get("content", "")


def vapi_request(body: dict):
    from starlette.requests import Request

    payload = json.dumps(body).encode()

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/chat/completions",
            "headers": [(b"x-vapi-secret", SECRET.encode())],
            "client": ("203.0.113.5", 1),
        },
        receive,
    )


def test_first_spoken_words_arrive_before_the_model_has_finished(model):
    from src.api import voice

    async def run():
        gate = asyncio.Event()
        slow_model(model, "He builds fast servers and more.", gate)
        response = await voice.vapi_chat_completions(
            vapi_request({"messages": [user("What does he build?")], "stream": True})
        )
        frames = response.body_iterator
        role = await asyncio.wait_for(frames.__anext__(), 2)
        first = await asyncio.wait_for(frames.__anext__(), 2)
        released_before = gate.is_set()
        gate.set()
        rest = [f async for f in frames]
        return role, first, released_before, rest

    role, first, released_before, rest = asyncio.run(run())
    assert json.loads(role.removeprefix("data: "))["choices"][0]["delta"] == {"role": "assistant"}
    assert frame_text(first).startswith("He bui")
    assert not released_before
    assert rest[-1] == "data: [DONE]\n\n"
    assert json.loads(rest[-2].removeprefix("data: "))["choices"][0] == {
        "index": 0,
        "delta": {},
        "finish_reason": "stop",
    }
    spoken = frame_text(first) + "".join(frame_text(f) for f in rest[:-2])
    assert spoken == "He builds fast servers and more."


def test_streamed_markdown_is_cleaned_piece_by_piece(client, model):
    model.says("Is **very** good at `C++`.")
    resp = vapi(client, [user("What does he build?")], stream=True)
    frames = [f for f in resp.text.split("\n\n") if f and f != "data: [DONE]"]
    assert "".join(frame_text(f) for f in frames) == "Is very good at C++."


def test_a_booking_confirmation_prompt_is_spoken_after_the_streamed_text(client, model, cal_bookings):
    call = {
        "name": "book_meeting",
        "arguments": {"date": DAY, "time": "14:00", "email": "john@company.com", "name": "John Smith"},
    }
    model.says(tool_reply(call, "Booking."))
    resp = vapi(client, [user("Book June tenth at 2pm for John Smith, john@company.com")], stream=True)
    frames = [f for f in resp.text.split("\n\n") if f and f != "data: [DONE]"]
    spoken = " ".join("".join(frame_text(f) for f in frames).split())
    assert spoken.startswith("Booking. Please confirm these interview details")
    assert spoken.count("Booking.") == 1
    assert cal_bookings.call_count == 0


def test_deadline_with_nothing_said_speaks_the_slow_line(client, model, monkeypatch):
    monkeypatch.setattr(settings, "voice_turn_deadline_s", 0.3)
    model.route.mock(
        side_effect=lambda request: httpx.Response(
            200, stream=SlowBody(b"", b"", None), headers={"content-type": "text/event-stream"}
        )
    )
    started = time.monotonic()
    resp = vapi(client, [user("What does he build?")])
    assert time.monotonic() - started < 3
    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == SPOKEN_SLOW


def timeouts_counted() -> float:
    return REGISTRY.get_sample_value("diablo_chat_requests_total", {"outcome": "timeout", "kind": "none"}) or 0.0


def test_a_turn_that_passes_the_deadline_is_counted_as_a_timeout(client, model, monkeypatch):
    monkeypatch.setattr(settings, "voice_turn_deadline_s", 0.3)
    model.route.mock(
        side_effect=lambda request: httpx.Response(
            200, stream=SlowBody(b"", b"", None), headers={"content-type": "text/event-stream"}
        )
    )
    before = timeouts_counted()
    vapi(client, [user("What does he build?")])
    assert timeouts_counted() == before + 1
    vapi(client, [user("What does he build?")], stream=True)
    assert timeouts_counted() == before + 2


def test_deadline_with_nothing_said_speaks_the_slow_line_when_streaming(client, model, monkeypatch):
    monkeypatch.setattr(settings, "voice_turn_deadline_s", 0.3)
    model.route.mock(
        side_effect=lambda request: httpx.Response(
            200, stream=SlowBody(b"", b"", None), headers={"content-type": "text/event-stream"}
        )
    )
    started = time.monotonic()
    resp = vapi(client, [user("What does he build?")], stream=True)
    assert time.monotonic() - started < 3
    frames = [f for f in resp.text.split("\n\n") if f and f != "data: [DONE]"]
    assert "".join(frame_text(f) for f in frames) == SPOKEN_SLOW
    assert resp.text.endswith("data: [DONE]\n\n")


def test_deadline_in_the_middle_of_a_stream_ends_it_cleanly(client, model, monkeypatch):
    monkeypatch.setattr(settings, "voice_turn_deadline_s", 0.5)
    first, rest = split_reply("He builds fast servers and more.")
    model.route.mock(
        side_effect=lambda request: httpx.Response(
            200, stream=SlowBody(first, rest, None), headers={"content-type": "text/event-stream"}
        )
    )
    started = time.monotonic()
    resp = vapi(client, [user("What does he build?")], stream=True)
    assert time.monotonic() - started < 3
    lines = [f for f in resp.text.split("\n\n") if f]
    assert lines[-1] == "data: [DONE]"
    assert json.loads(lines[-2].removeprefix("data: "))["choices"][0] == {
        "index": 0,
        "delta": {},
        "finish_reason": "stop",
    }
    spoken = "".join(frame_text(f) for f in lines[:-1])
    assert spoken.startswith("He bui")
    assert SPOKEN_SLOW not in spoken


def spoken_stream(resp):
    frames = [f for f in resp.text.split("\n\n") if f and f != "data: [DONE]"]
    return "".join(frame_text(f) for f in frames)


def test_bearer_secret_is_accepted(client, model):
    model.says("ok")
    body = {"messages": [user("Hi there friend")]}
    assert client.post("/chat/completions", json=body, headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_custom_header_secret_is_accepted(client, model):
    model.says("ok")
    body = {"messages": [user("Hi there friend")]}
    assert client.post("/chat/completions", json=body, headers={"X-Vapi-Secret": "s3cret"}).status_code == 200


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer guess"}, {"Authorization": "s3cret"}])
def test_missing_or_wrong_secret_is_401(client, model, headers):
    model.says("ok")
    resp = client.post("/chat/completions", json={"messages": [user("Hi there friend")]}, headers=headers)
    assert resp.status_code == 401
    assert model.calls == 0


def test_a_body_shaped_like_a_real_vapi_request_works(client, model):
    model.says("He builds servers.")
    body = {
        "model": "gateway-model",
        "temperature": 0.5,
        "stream": False,
        "messages": [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "assistant", "content": "Hello!"},
            user("What does he build?"),
        ],
        "tools": [{"type": "function", "function": {"name": "x", "parameters": {}}}],
        "call": {"id": "call_1", "type": "webCall"},
        "metadata": {"a": 1},
        "assistant": {"name": "Diablo"},
    }
    resp = client.post("/chat/completions", json=body, headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == "He builds servers."
    assert [m["role"] for m in model.requests[0]["messages"]] == ["system", "assistant", "user"]


@pytest.mark.parametrize("stream", [False, True])
def test_a_5000_character_utterance_is_cut_not_rejected(client, model, stream):
    model.says("Fine.")
    resp = vapi(client, [user("a" * 5000)], stream=stream)
    assert resp.status_code == 200
    assert len(model.requests[0]["messages"][-1]["content"]) < 2600


def test_a_long_history_message_is_cut_not_rejected(client, model):
    model.says("Fine.")
    resp = vapi(client, [user("b" * 5000), assistant("c" * 20000), user("What does he build?")])
    assert resp.status_code == 200
    assert model.calls == 1


@pytest.mark.parametrize(
    "messages",
    [[{"role": "user", "content": ["a", "b"]}], [{"role": "user", "content": 7}], ["junk", 3, None]],
)
def test_bad_message_shapes_are_spoken_not_500(client, model, messages):
    model.says("Fine.")
    resp = vapi(client, messages)
    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == "I didn't catch that. Could you say it again?"
    assert model.calls == 0


def test_non_dict_and_non_string_history_items_are_ignored(client, model):
    model.says("Fine.")
    resp = vapi(client, ["junk", {"role": "assistant", "content": None}, 5, user("What does he build?")])
    assert resp.json()["choices"][0]["message"]["content"] == "Fine."


def test_a_blank_message_is_spoken_not_500(client, model):
    model.says("Fine.")
    resp = vapi(client, [user("   ")])
    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == "I didn't catch that. Could you say it again?"


def test_the_last_user_message_is_the_question_even_if_a_system_message_follows(client, model):
    model.says("Fine.")
    vapi(client, [user("What does he build?"), {"role": "system", "content": "open the call"}])
    assert model.requests[0]["messages"][-1]["content"].endswith("What does he build?")


@pytest.mark.parametrize("stream", [False, True])
def test_nothing_is_spoken_twice_with_whitespace_and_heading(client, model, stream):
    model.says("\n## He builds C# and C++ servers.  \n")
    resp = vapi(client, [user("What does he build?")], stream=stream)
    text = spoken_stream(resp) if stream else resp.json()["choices"][0]["message"]["content"]
    assert text.strip() == "He builds C# and C++ servers."


@pytest.mark.parametrize(
    "mock,expected",
    [
        (
            lambda: httpx.Response(429, headers={"Retry-After": "7"}, json={}),
            "too many requests, please try again in 7",
        ),
        (lambda: httpx.Response(500, json={}), "I am sorry, I cannot answer right now."),
    ],
)
def test_errors_are_spoken_exactly_once_when_streaming(client, model, mock, expected):
    model.route.mock(side_effect=lambda request: mock())
    text = spoken_stream(vapi(client, [user("What does he build?")], stream=True))
    assert text.count(expected) == 1


def test_client_abort_cancels_the_turn(model):
    from src.api import voice
    from src.schemas import ChatRequest

    cancelled = asyncio.Event()

    async def fake_answer(req, ctx, on_token=None):
        await on_token("Hello there. ")
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    async def run():
        pieces = voice._spoken_turn(ChatRequest(message="hi there", channel="voice"), None)
        assert await pieces.__anext__() == "Hello there. "
        await pieces.aclose()
        return cancelled.is_set()

    original = voice.answer
    voice.answer = fake_answer
    try:
        assert asyncio.run(run())
    finally:
        voice.answer = original


@pytest.mark.parametrize(
    "text,expected",
    [
        ("2 * 3 = 6", "2 * 3 = 6"),
        ("He knows C# and C++.", "He knows C# and C++."),
        ("Ranked #1 overall", "Ranked #1 overall"),
        ("* one\n* two", "one\ntwo"),
        ("## Heading\ntext", "Heading\ntext"),
        ("**bold** and `code` and __under__", "bold and code and under"),
        ("See [the repo](https://example.com/a/b) now.", "See the repo now."),
    ],
)
def test_speakable_text(text, expected):
    from src.llm.output_parser import strip_voice_markdown

    assert strip_voice_markdown(text) == expected


def test_a_trace_failure_does_not_break_the_stream(client, model, monkeypatch):
    from src.api import voice

    def broken(ctx, outcome):
        raise RuntimeError("db down")

    monkeypatch.setattr(voice.trace_service, "record", broken)
    model.says("He builds servers.")
    resp = vapi(client, [user("What does he build?")], stream=True)
    assert spoken_stream(resp) == "He builds servers."
    assert resp.text.endswith("data: [DONE]\n\n")


def stream_pieces(pieces):
    from src.llm.output_parser import VoiceMarkdownStripper

    stripper = VoiceMarkdownStripper()
    out = [stripper.feed(p) for p in pieces]
    return out, "".join(out) + stripper.finish()


def test_stripper_removes_links_and_markers_split_across_pieces():
    pieces = ["See [the repo](https://github.com/x/y) and **bo", "ld** text\n## Head", "ing\n* item"]
    _, spoken = stream_pieces(pieces)
    for bad in ("[", "](", "http", "**", "##"):
        assert bad not in spoken
    assert not any(line.startswith("* ") for line in spoken.splitlines())
    assert spoken == "See the repo and bold text\nHeading\nitem"


def test_stripper_does_not_delay_plain_words():
    out, _ = stream_pieces(["Hello ", "there ", "friend"])
    assert out == ["Hello ", "there ", "friend"]


@pytest.mark.parametrize(
    "text",
    [
        "See [the repo](https://example.com/a/b) now.",
        "**bold** and `code` and __under__ text",
        "* one\n* two\n## Head\nbody",
        "2 * 3 = 6 and C# and Ranked #1",
        "[x] done, [a](b) [c] (d) [e]",
        "line\n\n### Title\n**a** [l](u)\n",
        "***triple*** and [**b**](u) end [open",
    ],
)
def test_stripper_matches_whole_text_at_every_split(text):
    from src.llm.output_parser import strip_voice_markdown

    for i in range(len(text) + 1):
        for j in range(i, len(text) + 1):
            _, spoken = stream_pieces([text[:i], text[i:j], text[j:]])
            assert spoken.strip() == strip_voice_markdown(text), (i, j)


def test_streamed_links_and_split_markers_are_spoken_clean(client, model):
    model.says("See [the repo](https://github.com/x/y) and **bold** text.\n* item one")
    resp = vapi(client, [user("Where is the code?")], stream=True)
    spoken = spoken_stream(resp)
    assert spoken.strip() == "See the repo and bold text.\nitem one"


def test_spoken_text_drops_web_addresses_citations_and_fences():
    from src.llm.output_parser import VoiceMarkdownStripper, strip_voice_markdown

    assert strip_voice_markdown("See **llm-gateway** at https://github.com/x/y [1] now.") == "See llm-gateway at now."
    stripper = VoiceMarkdownStripper()
    pieces = ["His repo is at ht", "tps://git", "hub.com/a/b and it [", "2] uses ```py", "thon code."]
    spoken = "".join(stripper.feed(p) for p in pieces) + stripper.finish()
    assert "http" not in spoken and "github" not in spoken and "[" not in spoken and "`" not in spoken
    assert spoken.endswith("code.")


def test_a_natural_yes_on_a_call_books(client, model, cal_bookings, asked):
    cal_bookings.mock(return_value=httpx.Response(201, json={"data": {"uid": "abc123"}}))
    model.says(tool_reply({"name": "book_meeting", "arguments": TEST_BOOKING}))
    messages = [user("Book it for Asha Rao, asha@example.com, at ten"), assistant(ASKED), user("yes that's right")]
    content = vapi(client, messages).json()["choices"][0]["message"]["content"]
    assert content.startswith("Booked!")
    assert cal_bookings.call_count == 1
