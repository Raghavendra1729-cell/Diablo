"""Shared fixtures. Every patch target lives here."""

import json
import uuid

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

import main
from src.config import settings
from src.llm import llm_client
from src.retrieval import retriever
from src.retrieval.retriever import RetrievedChunk
from src.services import booking, chat_service, match_service, status_service
from src.tools import calendar_tools, live_common
from src.vectordb import vector_store
from tests import fakes
from tests.dates import DAY

CAL_BASE = "https://api.cal.com/v2"
FAKE_CAL_KEY = "cal_test_key"
FAKE_EVENT_TYPE_ID = "12345"
FAKE_GATEWAY_KEY = "gw_test_key"
FAKE_HF_TOKEN = "hf_test_token"
CONTEXT_CHUNK = RetrievedChunk(
    repo="Raghavendra1729-cell/Multithreaded-Http-Server",
    path="src/server.py",
    sha="a" * 40,
    start_line=41,
    end_line=78,
    kind="code",
    score=0.8,
    rank=1,
    text="Raghavendra built a multithreaded HTTP server in C++.",
)


def sse_body(content: str, piece: int = 7, finish: str = "stop") -> str:
    """An OpenAI streaming body that delivers content in small pieces."""

    def chunk(delta, finish=None):
        return {
            "id": "chatcmpl-test",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": "test-model",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }

    chunks = [chunk({"role": "assistant", "content": ""})]
    chunks += [chunk({"content": content[i : i + piece]}) for i in range(0, len(content), piece)]
    chunks.append(chunk({}, finish))
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def sse_response(content: str, finish: str = "stop") -> httpx.Response:
    body = sse_body(content, finish=finish).encode()
    return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})


def tool_reply(call: dict, prose: str = "") -> str:
    """A model reply that asks for a tool, with optional prose before the TOOL line."""
    return (f"{prose}\n" if prose else "") + "TOOL: " + json.dumps(call)


def read_events(resp: httpx.Response) -> list:
    events = []
    for block in resp.text.split("\n\n") if resp.status_code == 200 else []:
        if block:
            name, data = block.split("\n")
            events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def stream_events(client, message: str, history: list[dict] | None = None):
    resp = client.post("/v1/chat/stream", json={"message": message, "history": history or []})
    return resp, read_events(resp)


def done_event(events: list) -> dict:
    return dict(events)["done"]


class ScriptedModel:
    """Answers consecutive model calls with the given contents and records request bodies.
    A (content, finish_reason) pair scripts a reply that stops for another reason, such as "length"."""

    def __init__(self, route):
        self.route = route
        self.requests: list[dict] = []
        self.headers: list[httpx.Headers] = []
        self.raw: list[bytes] = []
        self.script: list[str] = []

    def says(self, *contents: str | tuple[str, str]) -> "ScriptedModel":
        self.script = list(contents)
        self.route.side_effect = self._answer
        return self

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        self.headers.append(request.headers)
        self.raw.append(request.content)
        if len(self.requests) > len(self.script):
            raise AssertionError("model was called more often than the test scripted")
        reply = self.script[len(self.requests) - 1]
        return sse_response(*reply) if isinstance(reply, tuple) else sse_response(reply)

    @property
    def calls(self) -> int:
        return len(self.requests)


TEST_BOOKING = {"date": DAY, "time": "10:00", "email": "asha@example.com", "name": "Asha Rao"}


@pytest.fixture
def asked():
    """Diablo asked the test client to confirm the test booking, as it does before any booking."""
    from src.api.deps import hash_visitor
    from src.llm.schemas import BookMeetingCall

    call = BookMeetingCall.model_validate({"name": "book_meeting", "arguments": TEST_BOOKING})
    booking.ask_to_confirm(call, hash_visitor("testclient"))


@pytest.fixture(autouse=True)
def fake_settings(monkeypatch):
    monkeypatch.setattr(settings, "cal_api_key", FAKE_CAL_KEY)
    monkeypatch.setattr(settings, "cal_event_type_id", FAKE_EVENT_TYPE_ID)
    monkeypatch.setattr(settings, "gateway_key", FAKE_GATEWAY_KEY)
    monkeypatch.setattr(settings, "hf_token", "")
    monkeypatch.setattr(settings, "visitor_id_salt", "test-salt")
    monkeypatch.setattr(calendar_tools, "_http_client", None)
    calendar_tools.clear_slots_cache()
    monkeypatch.setattr(live_common, "_shared", None)
    live_common.clear_cache()
    monkeypatch.setattr(llm_client, "_clients", {})
    llm_client._fallback_times.clear()
    monkeypatch.setattr(status_service, "_status_cache", None)
    monkeypatch.setattr(status_service, "_status_building", None)
    booking._asked.clear()


@pytest.fixture(autouse=True)
def retrieval(monkeypatch):
    """Fixed context instead of Qdrant and the embedding model."""
    queries: list[str] = []

    def fake_search(query):
        queries.append(query)
        return [CONTEXT_CHUNK]

    monkeypatch.setattr(chat_service, "search_for_answer", fake_search)
    monkeypatch.setattr(retriever, "file_cards_in", lambda repo, question, limit: [])
    for service in (chat_service, match_service):
        monkeypatch.setattr(service, "repo_names", lambda: [CONTEXT_CHUNK.repo, "Raghavendra1729-cell/Portfolio"])
    return queries


@pytest.fixture(autouse=True)
def http_mock():
    """Any request without a matching route fails the test."""
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        yield mock


@pytest.fixture
def model(http_mock) -> ScriptedModel:
    return ScriptedModel(http_mock.post(f"{settings.gateway_url}/chat/completions"))


@pytest.fixture
def direct_model(http_mock, monkeypatch) -> ScriptedModel:
    monkeypatch.setattr(settings, "hf_token", FAKE_HF_TOKEN)
    return ScriptedModel(http_mock.post(f"{settings.direct_llm_url}/chat/completions"))


@pytest.fixture
def cal_slots(http_mock):
    return http_mock.get(f"{CAL_BASE}/slots")


@pytest.fixture
def cal_bookings(http_mock):
    return http_mock.post(f"{CAL_BASE}/bookings")


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


@pytest.fixture
def pg():
    """An empty, migrated-on-demand Postgres schema, or a skip when there is no server."""
    from tests import pg as pgdb

    if not pgdb.reachable():
        pytest.skip(f"no Postgres at {settings.database_url}")
    pgdb.reset()
    return pgdb


@pytest.fixture
def store(monkeypatch):
    try:
        QdrantClient(url=settings.qdrant_url, timeout=3).get_collections()
    except Exception:
        pytest.skip(f"no Qdrant at {settings.qdrant_url}")
    name = f"diablo_test_{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(settings, "collection", name)
    monkeypatch.setattr(retriever, "_repo_names_cache", None)
    vector_store.ensure_collection(dense_dim=fakes.DIM)
    yield name
    vector_store.get_client().delete_collection(name)


@pytest.fixture
def embed(store, monkeypatch):
    return fakes.install(monkeypatch)
