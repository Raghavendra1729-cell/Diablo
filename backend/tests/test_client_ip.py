from fastapi import Request

from src.api.deps import client_ip
from src.config import settings


def make_request(forwarded: str | None, socket_ip: str = "10.0.0.5") -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": (socket_ip, 1234)})


def test_forwarded_header_is_ignored_without_a_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy", False)
    assert client_ip(make_request("8.8.8.8")) == "10.0.0.5"


def test_rightmost_public_forwarded_address_behind_a_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy", True)
    assert client_ip(make_request("1.1.1.1, 8.8.8.8, 10.0.0.2")) == "8.8.8.8"


def test_trusted_proxy_without_header_uses_the_socket(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy", True)
    assert client_ip(make_request(None)) == "10.0.0.5"
