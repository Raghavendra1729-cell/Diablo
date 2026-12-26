import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import AsyncIterator

import httpx
from openai import APIConnectionError, APIStatusError, AsyncOpenAI, RateLimitError
from prometheus_client import Counter

from src.config import settings

logger = logging.getLogger(__name__)

FALLBACKS = Counter("diablo_llm_fallback", "Model calls sent to the direct provider")
FALLBACK_REFUSED = Counter("diablo_llm_fallback_refused", "Direct calls refused by the per-minute cap")
CALLS = Counter("diablo_llm_calls", "Model calls", ["provider", "outcome"])

_clients: dict[str, AsyncOpenAI] = {}
_fallback_times: deque[float] = deque()


class RateLimited(Exception):
    def __init__(self, retry_after: int, reason: str = "rate_limit_exceeded"):
        super().__init__(f"{reason}, retry after {retry_after}s")
        self.retry_after = retry_after
        self.reason = reason


class ModelUnavailable(Exception):
    pass


class ModelBusy(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"no first token in time, retry after {retry_after}s")
        self.retry_after = retry_after


class GatewayDown(Exception):
    """The gateway failed before any text arrived, so the direct provider may be tried."""

    def __init__(self, reason: str, timed_out: bool = False):
        super().__init__(reason)
        self.timed_out = timed_out


@dataclass
class CallContext:
    request_id: str
    visitor_id: str
    channel: str
    provider: str | None = None
    fallback: bool = False
    finish_reason: str | None = None
    # time.perf_counter() when the model's stream sent its first piece, with or without text.
    first_piece_at: float | None = None


def _client(name: str) -> AsyncOpenAI:
    if name not in _clients:
        if name == "gateway":
            url, key = settings.gateway_url, settings.gateway_key
            timeout = httpx.Timeout(30, connect=settings.gateway_connect_timeout_s)
        else:
            url, key = settings.direct_llm_url, settings.hf_token
            timeout = httpx.Timeout(30, connect=5)
        _clients[name] = AsyncOpenAI(base_url=url, api_key=key or "none", timeout=timeout, max_retries=0)
    return _clients[name]


async def close_clients() -> None:
    for client in _clients.values():
        await client.close()
    _clients.clear()


def _retry_after(error: RateLimitError) -> int:
    try:
        return max(1, int(error.response.headers.get("retry-after", "")))
    except ValueError:
        return 30


def _limit_reason(error: RateLimitError) -> str:
    """The gateway's error code: rate_limit_exceeded, user_rate_limit_exceeded or budget_exceeded."""
    body = error.body if isinstance(error.body, dict) else {}
    inner = body.get("error") if isinstance(body.get("error"), dict) else body
    code = inner.get("code")
    return code if isinstance(code, str) and code else "rate_limit_exceeded"


def _fallback_allowed() -> bool:
    now = time.monotonic()
    while _fallback_times and now - _fallback_times[0] > 60:
        _fallback_times.popleft()
    if len(_fallback_times) >= settings.fallback_max_per_minute:
        return False
    _fallback_times.append(now)
    return True


async def _start(
    ctx: CallContext, name: str, model: str, messages: list[dict], max_tokens: int, temperature: float, **extra
):
    """Opens the stream and reads until the first chunk that has text.
    Returns (stream, iterator, first text); the text is None if the stream ended without any."""
    stream = await _client(name).chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
        top_p=settings.top_p,
        stream=True,
        **extra,
    )
    iterator = stream.__aiter__()
    try:
        async for chunk in iterator:
            ctx.first_piece_at = ctx.first_piece_at or time.perf_counter()
            if _text(chunk):
                return stream, iterator, _text(chunk)
    except BaseException:
        await stream.close()
        raise
    await stream.close()
    return stream, iterator, None


def _text(chunk) -> str:
    if chunk is None or not chunk.choices:
        return ""
    return chunk.choices[0].delta.content or ""


async def _deltas(stream, iterator, first: str, ctx: CallContext) -> AsyncIterator[str]:
    try:
        yield first
        async for chunk in iterator:
            if _text(chunk):
                yield _text(chunk)
            if chunk.choices and chunk.choices[0].finish_reason:
                ctx.finish_reason = chunk.choices[0].finish_reason
    finally:
        await stream.close()


async def _gateway(alias, messages, ctx, max_tokens, temperature) -> AsyncIterator[str]:
    extra = {"user": ctx.visitor_id, "extra_headers": {"X-Request-Id": ctx.request_id}}
    try:
        stream, iterator, first = await asyncio.wait_for(
            _start(ctx, "gateway", alias, messages, max_tokens, temperature, **extra),
            settings.gateway_first_token_timeout_s,
        )
    except RateLimitError as e:
        CALLS.labels("gateway", "rate_limited").inc()
        raise RateLimited(_retry_after(e), _limit_reason(e)) from e
    except APIStatusError as e:
        CALLS.labels("gateway", "error").inc()
        if e.status_code >= 500:
            raise GatewayDown(f"http {e.status_code}") from e
        raise ModelUnavailable(f"gateway rejected the request with {e.status_code}") from e
    except asyncio.TimeoutError as e:
        CALLS.labels("gateway", "error").inc()
        raise GatewayDown("no first token in time", timed_out=True) from e
    except (APIConnectionError, httpx.TransportError) as e:
        CALLS.labels("gateway", "error").inc()
        raise GatewayDown(type(e).__name__) from e
    if first is None:
        CALLS.labels("gateway", "error").inc()
        raise GatewayDown("stream ended before any text")
    ctx.provider = "gateway"
    try:
        async for delta in _deltas(stream, iterator, first, ctx):
            yield delta
    except Exception as e:
        CALLS.labels("gateway", "error").inc()
        raise ModelUnavailable("gateway stream broke") from e
    CALLS.labels("gateway", "ok").inc()


def _reason(error: Exception) -> str:
    if isinstance(error, APIStatusError):
        body = error.body if isinstance(error.body, dict) else {}
        inner = body.get("error") if isinstance(body.get("error"), dict) else body
        message = inner.get("message") if isinstance(inner.get("message"), str) else ""
        return f"http {error.status_code} {message}".strip()[:200]
    if isinstance(error, ModelUnavailable):
        return str(error)
    return type(error).__name__


async def _direct(alias, messages, ctx, max_tokens, temperature) -> AsyncIterator[str]:
    if not _fallback_allowed():
        FALLBACK_REFUSED.inc()
        raise ModelUnavailable("fallback limit reached")
    FALLBACKS.inc()
    ctx.fallback = True
    try:
        stream, iterator, first = await _start(
            ctx,
            "direct",
            settings.direct_models[alias],
            messages,
            max_tokens,
            temperature,
        )
        if first is None:
            raise ModelUnavailable("direct stream ended before any text")
        ctx.provider = "direct"
        async for delta in _deltas(stream, iterator, first, ctx):
            yield delta
    except Exception as e:
        CALLS.labels("direct", "error").inc()
        logger.warning("direct provider failed", extra={"reason": _reason(e)})
        raise ModelUnavailable("direct provider failed") from e
    CALLS.labels("direct", "ok").inc()


async def stream_chat(
    alias: str, messages: list[dict], *, ctx: CallContext, max_tokens: int, temperature: float
) -> AsyncIterator[str]:
    ctx.provider = None
    ctx.fallback = False
    ctx.finish_reason = None
    ctx.first_piece_at = None
    if not settings.gateway_url:
        if not settings.hf_token:
            raise ModelUnavailable("GATEWAY_URL and HF_TOKEN are both empty")
    else:
        try:
            async for delta in _gateway(alias, messages, ctx, max_tokens, temperature):
                yield delta
            return
        except GatewayDown as e:
            if not settings.hf_token:
                if e.timed_out:
                    raise ModelBusy(settings.model_busy_retry_after_s) from e
                raise ModelUnavailable("gateway is down and HF_TOKEN is not set") from e
            logger.warning("gateway failed, trying the direct provider", extra={"reason": str(e)})
    async for delta in _direct(alias, messages, ctx, max_tokens, temperature):
        yield delta


async def complete_chat(
    alias: str, messages: list[dict], *, ctx: CallContext, max_tokens: int, temperature: float
) -> str:
    parts = [d async for d in stream_chat(alias, messages, ctx=ctx, max_tokens=max_tokens, temperature=temperature)]
    return "".join(parts)
