import hashlib
import hmac
import ipaddress

from fastapi import Request

from src.config import settings
from src.llm.llm_client import CallContext
from src.logging_setup import request_id_var


def client_ip(request: Request) -> str:
    socket_ip = request.client.host if request.client else "unknown"
    if not settings.trust_proxy:
        return socket_ip
    # Behind the Space proxy the rightmost public entry is the one the proxy added; earlier ones are client-controlled.
    forwarded = request.headers.get("x-forwarded-for", "")
    for candidate in reversed([part.strip() for part in forwarded.split(",") if part.strip()]):
        try:
            if ipaddress.ip_address(candidate).is_global:
                return candidate
        except ValueError:
            continue
    return socket_ip


def hash_visitor(value: str) -> str:
    return hashlib.sha256((settings.visitor_id_salt + value).encode()).hexdigest()[:16]


def vapi_authenticated(request: Request) -> bool:
    secret = settings.vapi_secret
    if not secret:
        return False
    auth = request.headers.get("authorization", "")
    bearer = auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""
    candidates = [bearer, request.headers.get("x-vapi-secret", "")]
    return any([hmac.compare_digest(c.encode(), secret.encode()) for c in candidates])


def make_context(request: Request, channel: str, call_id: str | None = None) -> CallContext:
    """call_id is only passed in once the request is known to come from Vapi."""
    visitor = hash_visitor(call_id or client_ip(request))
    return CallContext(request_id=request_id_var.get(), visitor_id=visitor, channel=channel)
