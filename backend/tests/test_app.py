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
