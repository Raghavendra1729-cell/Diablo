import logging
import re
import time
import uuid

from src.logging_setup import request_id_var

logger = logging.getLogger(__name__)

_VALID_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class RequestContextMiddleware:
    """Gives every request a server-made id, returns it in X-Request-Id and writes one access log line.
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
        started = time.perf_counter()

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [*message.get("headers", []), (b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            extra = {
                "method": scope["method"],
                "path": scope["path"],
                "status": status,
                "ms": round((time.perf_counter() - started) * 1000),
            }
            if client_id:
                extra["client_request_id"] = client_id
            logger.info("request", extra=extra)
            request_id_var.reset(token)
