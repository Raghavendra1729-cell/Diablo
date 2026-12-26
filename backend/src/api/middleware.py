import asyncio
import logging
import re
import time
import uuid

from prometheus_client import Counter, Histogram

from src.logging_setup import request_id_var

logger = logging.getLogger(__name__)

_VALID_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

CLIENT_CLOSED = 499
# Asked every few seconds by the health check, the proxy and Prometheus. A good, quick answer is not worth a log line.
PROBES = frozenset({"/health", "/ready", "/metrics"})
SLOW_PROBE_S = 1.0
KNOWN_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
HTTP_REQUESTS = Counter("diablo_http_requests", "HTTP requests", ["method", "route", "status"])
HTTP_DURATION = Histogram(
    "diablo_http_request_duration_seconds",
    "Seconds from the request arriving to the response ending (for a streamed answer, the whole stream)",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60),
)


def route_label(scope) -> str:
    """The route template, never the raw path, so a scanner asking for a thousand made-up paths cannot
    make a thousand time series. The router writes the matched route into the scope."""
    route = scope.get("route")
    if route is not None:
        return route.path
    return scope.get("root_path") or "unmatched"


def worth_logging(path: str, status: int, seconds: float) -> bool:
    return path not in PROBES or status >= 400 or seconds >= SLOW_PROBE_S


class RequestContextMiddleware:
    """Gives every request a server-made id, returns it in X-Request-Id, writes one access log line
    (not for good, quick probes) and counts and times the request by route.
    A valid id sent by the caller is only logged as client_request_id."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = "req_" + uuid.uuid4().hex[:16]
        client_id = incoming if _VALID_ID.fullmatch(incoming) else None
        token = request_id_var.set(request_id)
        status = 500
        started_response = False
        started = time.perf_counter()

        async def send_with_id(message):
            nonlocal status, started_response
            if message["type"] == "http.response.start":
                started_response = True
                status = message["status"]
                message["headers"] = [*message.get("headers", []), (b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except asyncio.CancelledError:
            # The client went away before any response started. That is not a server error, so it is
            # counted and logged as 499 (the code nginx uses for "client closed the request").
            if not started_response:
                status = CLIENT_CLOSED
            raise
        finally:
            seconds = time.perf_counter() - started
            method = scope["method"] if scope["method"] in KNOWN_METHODS else "OTHER"
            route = route_label(scope)
            HTTP_REQUESTS.labels(method, route, str(status)).inc()
            HTTP_DURATION.labels(method, route).observe(seconds)
            if worth_logging(scope["path"], status, seconds):
                self._log(scope, status, seconds, client_id)
            request_id_var.reset(token)

    @staticmethod
    def _log(scope, status: int, seconds: float, client_id: str | None) -> None:
        extra = {
            "method": scope["method"],
            "path": scope["path"],
            "status": status,
            "ms": round(seconds * 1000),
        }
        if client_id:
            extra["client_request_id"] = client_id
        logger.info("request", extra=extra)
