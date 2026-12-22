import hashlib
import hmac
import ipaddress

from fastapi import Header, HTTPException, Request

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


def _bearer(authorization: str) -> str:
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def require_admin(x_admin_key: str = Header(""), authorization: str = Header("")) -> None:
    """The key comes in X-Admin-Key, or as a bearer token because Prometheus can only send Authorization."""
    if not settings.admin_enabled:
        raise HTTPException(404, "Not Found")
    key = settings.admin_key.encode()
    sent_header = hmac.compare_digest(x_admin_key.encode(), key)
    sent_bearer = hmac.compare_digest(_bearer(authorization).encode(), key)
    if not (sent_header or sent_bearer):
        raise HTTPException(401, "Wrong admin key")


def require_metrics(x_admin_key: str = Header(""), authorization: str = Header("")) -> None:
    """/metrics only: the admin key as above, or METRICS_TOKEN as a bearer token. Nothing else takes the token."""
    if not (settings.admin_enabled or settings.metrics_token_enabled):
        raise HTTPException(404, "Not Found")
    bearer = _bearer(authorization).encode()
    if settings.admin_enabled:
        key = settings.admin_key.encode()
        if hmac.compare_digest(x_admin_key.encode(), key) or hmac.compare_digest(bearer, key):
            return
    if settings.metrics_token_enabled and hmac.compare_digest(bearer, settings.metrics_token.encode()):
        return
    raise HTTPException(401, "Wrong key")


def vapi_authenticated(request: Request) -> bool:
    secret = settings.vapi_secret
    if not secret:
        return False
    bearer = _bearer(request.headers.get("authorization", ""))
    candidates = [bearer, request.headers.get("x-vapi-secret", "")]
    return any([hmac.compare_digest(c.encode(), secret.encode()) for c in candidates])


def make_context(request: Request, channel: str, call_id: str | None = None) -> CallContext:
    """call_id is only passed in once the request is known to come from Vapi."""
    visitor = hash_visitor(call_id or client_ip(request))
    return CallContext(request_id=request_id_var.get(), visitor_id=visitor, channel=channel)
