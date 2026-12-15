"""Endpoints that need no model, retrieval or calendar."""

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "api"}


def test_stream_empty_message():
    response = client.post("/v1/chat/stream", json={"message": "", "channel": "web"})
    assert response.status_code == 422


BIG = b'{"message": "' + b"x" * (2 * 1024 * 1024) + b'"}'


def test_a_body_over_a_megabyte_is_refused_before_it_is_parsed():
    response = client.post("/v1/chat/stream", content=BIG, headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def test_a_streamed_body_without_a_length_is_capped_too():
    def pieces():
        for i in range(0, len(BIG), 65536):
            yield BIG[i : i + 65536]

    response = client.post("/v1/chat/stream", content=pieces(), headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def test_an_unauthenticated_voice_body_over_the_cap_is_refused():
    assert client.post("/chat/completions", content=BIG, headers={"Content-Type": "application/json"}).status_code in (
        401,
        413,
    )


def test_a_cross_site_browser_gets_no_cors_header_by_default():
    response = client.options(
        "/v1/chat/stream",
        headers={"Origin": "https://elsewhere.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in response.headers
