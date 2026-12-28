"""The real llm_client against the mock model server, through in-process transports."""

import asyncio

import httpx
import pytest
from openai import AsyncOpenAI

import mock_llm
from src.llm import llm_client
from src.llm.llm_client import CallContext, complete_chat, stream_chat
from src.services import match_service
from tests.conftest import CONTEXT_CHUNK

CONTEXT = (
    "Today is 2026-12-14 (IST).\n\n"
    "<context>\n[Source: resume.md lines 1-3]\nHe built a server. It is fast. It uses threads.\n</context>\n\nwhat?"
)


def openai_client(transport) -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url="http://mock/v1",
        api_key="k",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=transport),
    )


@pytest.fixture
def ctx():
    return CallContext(request_id="req_mock0001", visitor_id="abc", channel="web")


@pytest.fixture
def mock_app():
    return httpx.ASGITransport(app=mock_llm.app)


def ask(alias, messages, ctx):
    return asyncio.run(complete_chat(alias, messages, ctx=ctx, max_tokens=50, temperature=0))


def test_main_answers_with_the_first_two_sentences_of_the_context(monkeypatch, mock_app, ctx):
    monkeypatch.setitem(llm_client._clients, "gateway", openai_client(mock_app))
    messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": CONTEXT}]
    assert ask("main", messages, ctx) == "He built a server. It is fast."
    assert ctx.provider == "gateway"


def test_main_reads_the_context_of_the_last_user_message_only(monkeypatch, mock_app, ctx):
    monkeypatch.setitem(llm_client._clients, "gateway", openai_client(mock_app))
    old = CONTEXT.replace("He built a server.", "Old turn.")
    messages = [
        {"role": "user", "content": old},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": CONTEXT},
    ]
    assert ask("main", messages, ctx).startswith("He built a server.")


def test_main_without_context_says_it_does_not_know(monkeypatch, mock_app, ctx):
    monkeypatch.setitem(llm_client._clients, "gateway", openai_client(mock_app))
    empty = "<context>\nNo relevant context found.\n</context>\n\nwhat?"
    assert ask("main", [{"role": "user", "content": empty}], ctx) == "I do not have that information in my data."


def test_small_echoes_the_last_user_message_in_word_sized_deltas(monkeypatch, mock_app, ctx):
    monkeypatch.setitem(llm_client._clients, "gateway", openai_client(mock_app))

    async def collect():
        messages = [{"role": "user", "content": "first"}, {"role": "user", "content": "john at example dot com"}]
        return [d async for d in stream_chat("small", messages, ctx=ctx, max_tokens=20, temperature=0)]

    deltas = asyncio.run(collect())
    assert deltas == ["john ", "at ", "example ", "dot ", "com"]


def test_a_whole_match_runs_on_the_mock(monkeypatch, mock_app, ctx):
    monkeypatch.setitem(llm_client._clients, "gateway", openai_client(mock_app))
    monkeypatch.setattr(match_service, "retrieve", lambda query, top_k: [CONTEXT_CHUNK])

    async def run(text):
        async def on_stage(stage):
            pass

        return await match_service.match(text, ctx, on_stage)

    job = asyncio.run(run("We are hiring.\n- HTTP servers in C++\n- Salesforce\n- 3 years of experience"))
    assert [(p.text, p.verdict) for p in job.points] == [("HTTP servers in C++", "backed"), ("Salesforce", "none")]
    assert job.ask == ["3 years of experience"]
    assert asyncio.run(run("A recipe for lemon cake.")).message == match_service.NOT_A_JOB


def test_non_stream_requests_are_supported_by_the_mock(mock_app):
    async def post():
        async with httpx.AsyncClient(transport=mock_app, base_url="http://mock") as c:
            return await c.post(
                "/v1/chat/completions", json={"model": "small", "messages": [{"role": "user", "content": "echo me"}]}
            )

    body = asyncio.run(post()).json()
    assert body["choices"][0]["message"]["content"] == "echo me"


def test_mock_status_has_the_gateway_shape_the_status_page_reads():
    from src.services.status_service import _provider_list

    body = asyncio.run(mock_llm.provider_status())
    assert _provider_list(body) == [{"name": "mock", "healthy": True, "last_seen": None}]
