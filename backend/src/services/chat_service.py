import asyncio
import contextlib
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from prometheus_client import Counter
from pydantic import TypeAdapter
from starlette.concurrency import run_in_threadpool

from src.config import settings
from src.db import repos as repo_rows
from src.db.pool import get_pool
from src.llm.llm_client import CallContext, stream_chat
from src.llm.output_parser import parse_tool_call
from src.llm.reply_stream import ReplyStream
from src.llm.schemas import ToolCallSchema
from src.prompts.prompt_templates import build_messages, tool_result_message
from src.retrieval.code_reader import with_code
from src.retrieval.names import repos_mentioned_in
from src.retrieval.query import rewrite
from src.retrieval.retriever import RetrievedChunk, repo_names, search_for_answer
from src.schemas import ChatRequest, ChatResponse, Message
from src.services import booking
from src.tools import live_router
from src.tools.base import ToolResult
from src.tools.calendar_tools import IST, today_ist
from src.tools.tool_executor import LIVE_TOOLS, TOOLS, available_tools, execute_tool
from src.utils.email_normalizer import extract_from_message, llm_fallback, wants_email_fix
from src.utils.guardrails import check_guardrails, detect_jailbreak, reply_kind

logger = logging.getLogger(__name__)

_TOOL_CALL = TypeAdapter(ToolCallSchema)
MODEL_OUTPUT = Counter("diablo_model_output", "Model replies by kind", ["outcome"])

TokenCallback = Callable[[str], Awaitable[None]]
StageCallback = Callable[[str], Awaitable[None]]

MAX_MODEL_CALLS = 2
NOT_FOUND_REPLY = "I could not find that."
RETRY_WITHOUT_TOOLS = "That tool call was not valid. Answer the visitor's question from the context, without tools."
BAD_TOOL_REPLY = "I could not do that step. Could you say it again?"
EMPTY_REPLY = "I could not put an answer together. Could you ask it another way?"
NOTE_OWN_TERMS = 3
INDEX_INFO_TIMEOUT_S = 1

_bookings: set[asyncio.Task] = set()
_SKIP_RETRIEVAL = re.compile(
    r"^(hi|hello|hey|yes|no|ok|okay|correct|sure|thanks|thank you|"
    r"book|schedule|who are you|what is your name)[^a-z]*$",
    re.IGNORECASE,
)


_RECAP = re.compile(
    r"\b(?:summari[sz]e|recap|sum up)\b.*\b(?:our|this|the|that)\s+(?:conversation|chat)"
    r"(?=\s*(?:[.?!,]|$)|\s+(?:so far|above|again|we|in|for|you|and)\b)"
    r"|\bwhat\s+(?:have\s+)?we(?:'ve|\s+have)?\s+(?:discussed|covered|talked\s+about|said)\b"
    r"|\bwhat\s+you(?:'ve|\s+have)?\s+(?:told|said\s+to)\s+me\b"
    r"|\beverything\s+(?:above|so\s+far|we\s+(?:discussed|covered|talked\s+about|said))\b"
    r"|\b(?:summari[sz]e|recap|sum up)\b.*\bso\s+far\b(?=.*\b(?:conversation|chat|we|you\s+told\s+me)\b)"
    r"|\bwhat\s+did\s+we\s+(?:discuss|cover|talk\s+about)\b",
    re.IGNORECASE,
)


@dataclass
class ChatOutcome:
    response: ChatResponse
    sources: list[dict] = field(default_factory=list)
    context: list[RetrievedChunk] = field(default_factory=list)
    kind: str = "answer"
    timings: dict[str, int] = field(default_factory=dict)
    tools: list[dict] = field(default_factory=list)


@dataclass
class _Prepared:
    question: str
    chunks: list[RetrievedChunk]
    messages: list[dict]
    previous_reply: str | None = None
    tools: list[dict] = field(default_factory=list)


@dataclass
class _Turn:
    prose: str
    tool: ToolCallSchema | None
    tool_text: str
    truncated: bool


class _Clock:
    def __init__(self):
        self.start = time.perf_counter()
        self.ms: dict[str, int] = {}

    def add(self, stage: str, since: float) -> None:
        self.ms[stage] = self.ms.get(stage, 0) + round((time.perf_counter() - since) * 1000)

    def elapsed(self) -> int:
        return round((time.perf_counter() - self.start) * 1000)


class _Speaker:
    def __init__(self, on_token: TokenCallback | None):
        self._on_token = on_token
        self._parts: list[str] = []
        self._gap = False

    async def say(self, text: str) -> None:
        if not text:
            return
        if self._gap:
            shown = "".join(self._parts)
            text, self._gap = "\n" * max(0, 2 - (len(shown) - len(shown.rstrip("\n")))) + text, False
        self._parts.append(text)
        if self._on_token:
            await self._on_token(text)

    def next_turn(self) -> None:
        self._gap = bool(self.text)

    @property
    def text(self) -> str:
        return "".join(self._parts).strip()


def _source(c: RetrievedChunk) -> dict:
    return {
        "repo": c.repo,
        "path": c.path,
        "sha": c.sha,
        "start_line": c.start_line,
        "end_line": c.end_line,
        "url": c.url,
        "score": c.score,
        "kind": c.kind,
        "origin": c.origin,
    }


def _cites_file(answer: str, path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    generic = name.startswith(("readme", "index.", "__init__", "main."))
    return "." in name and len(name) >= 6 and not generic and name in answer.lower()


def _note_terms(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9.+#@/-]{3,}", text.lower())}


def _note_is_used(note: RetrievedChunk, answer_terms: set[str], repo_terms: set[str]) -> bool:
    return len((answer_terms & _note_terms(note.text)) - repo_terms) >= NOTE_OWN_TERMS


def _backing(
    chunks: list[RetrievedChunk], answer: str, asked: str = "", show_all_if_none: bool = True
) -> list[RetrievedChunk]:
    """The chunks shown under an answer: every chunk of a repo the answer or the question names (in any case,
    or by a shorter spoken form like "HTTP server"; for a follow-up the questions before it count too, so
    "does it ..." keeps the repo it is about) or whose file the answer cites by name ("server.py"). A chunk
    of his notes is shown when no repo is, or when the answer has words that only that note has. Everything
    when that would leave nothing, unless show_all_if_none is off (an answer from a live tool is not backed by
    chunks that nothing in it names)."""
    repos = sorted({c.repo for c in chunks if c.short_repo.lower() != c.repo.split("/")[0].lower()})
    named = set(repos_mentioned_in(f"{asked}\n{answer}", repos))
    named |= {c.repo for c in chunks if c.kind != "profile" and _cites_file(answer, c.path)}
    from_repos = [c for c in chunks if c.kind != "profile" and c.repo in named]
    notes = [c for c in chunks if c.kind == "profile"]
    if from_repos:
        answer_terms = _note_terms(answer)
        repo_terms = set().union(*(_note_terms(c.text) for c in from_repos))
        notes = [c for c in notes if _note_is_used(c, answer_terms, repo_terms)]
    kept = [c for c in chunks if c in notes or c in from_repos]
    return kept or (chunks if show_all_if_none else [])


def _sources(chunks: list[RetrievedChunk]) -> list[dict]:
    seen, sources = set(), []
    for c in chunks:
        key = (c.repo, c.path, c.start_line, c.end_line)
        if key not in seen:
            seen.add(key)
            sources.append(_source(c))
    return sources


async def _fix_spoken_email(question: str, ctx: CallContext) -> str:
    email, fragment = extract_from_message(question)
    if not email and fragment:
        email = await llm_fallback(fragment, ctx)
        if email and email.upper() == "UNKNOWN":
            email = None
    return f"{question}\n[Email normalized: {email}]" if email else question


def _search(req: ChatRequest, question: str) -> list[RetrievedChunk]:
    return search_for_answer(rewrite(question, req.history[-settings.history_limit :], repo_names()))


def _is_recap(req: ChatRequest, question: str) -> bool:
    return bool(req.history) and bool(_RECAP.search(question))


def _recap_history(history: list[Message]) -> list[Message]:
    kept, used = [], 0
    for m in reversed(history):
        used += len(m.content)
        if used > settings.history_budget_chars and kept:
            break
        kept.append(m)
    return kept[::-1]


async def _retrieve(req: ChatRequest, question: str) -> list[RetrievedChunk]:
    if _is_recap(req, question):
        return []
    if req.channel == "voice" and _SKIP_RETRIEVAL.match(question):
        return []
    try:
        return await run_in_threadpool(_search, req, question)
    except Exception:
        logger.exception("retrieval failed")
        return []


def _live_route(req: ChatRequest, question: str) -> live_router.Route | None:
    """The live tool the server runs itself for this question, if it needs one and the channel offers it."""
    if _is_recap(req, question):
        return None
    users = [m.content for m in req.history if m.role == "user"]
    found = live_router.route(req.message.strip(), users[-1] if users else None, repo_names())
    allowed = {t.name for t in available_tools(req.channel)}
    return found if found and found.tool in allowed else None


async def _run_routed(found: live_router.Route, channel: str, tools: list[dict]) -> str:
    """Runs the routed tool and returns the LIVE DATA block that goes first in the context."""
    try:
        call = _TOOL_CALL.validate_python({"name": found.tool, "arguments": found.arguments})
        t = time.perf_counter()
        result = await execute_tool(call)
        _note_tool(tools, call, result, t, routed=True)
        return f"LIVE DATA, read just now:\n{TOOLS[call.name].result_text(result, found.arguments, channel)}"
    except Exception:
        logger.exception("routed live tool %s failed", found.tool)
        return "LIVE DATA: could not be read right now."


async def _index_info(chunks: list[RetrievedChunk]) -> list[str]:
    """One line saying when each repo in the context was indexed, so an answer can say how old its code is.
    One small query; a database that is down or slow just means no line."""
    names = sorted({c.repo for c in chunks})
    if not names:
        return []
    try:
        async with asyncio.timeout(INDEX_INFO_TIMEOUT_S):
            async with get_pool().connection() as conn:
                rows = await repo_rows.indexed_info(conn, names)
    except Exception as e:
        logger.info("index info skipped: %s", type(e).__name__)
        return []
    lines = [
        f"{r['full_name']} indexed {r['indexed_at'].astimezone(IST).strftime('%Y-%m-%d %H:%M')} IST "
        f"at commit {r['indexed_sha'][:7]}."
        for r in rows
        if r["indexed_at"]
    ]
    return ["INDEX INFO: " + " ".join(lines)] if lines else []


async def _prepare(req: ChatRequest, ctx: CallContext, clock: _Clock) -> _Prepared:
    question = req.message.strip()
    if req.channel == "voice" and wants_email_fix(question, req.history):
        question = await _fix_spoken_email(question, ctx)

    tools: list[dict] = []
    found = _live_route(req, question)
    live_task = asyncio.ensure_future(_run_routed(found, req.channel, tools)) if found else None
    t = time.perf_counter()
    chunks = await _retrieve(req, question)
    chunks = sorted(await with_code(chunks, req.message.strip()), key=lambda c: c.kind != "profile")
    clock.add("retrieve", t)
    live_block = []
    if live_task:
        t = time.perf_counter()
        live_block = [await live_task]
        clock.add("tools", t)

    kept = _recap_history(req.history) if _is_recap(req, question) else req.history[-settings.history_limit :]
    history = [{"role": m.role, "content": m.content} for m in kept]
    index_info = [] if _is_recap(req, question) else await _index_info(chunks)
    context = [*live_block, *(c.as_context() for c in chunks), *index_info]
    messages = build_messages(req.channel, history, question, context, today_ist())
    previous = req.history[-1].content if req.history and req.history[-1].role == "assistant" else None
    return _Prepared(question, chunks, messages, previous, tools)


async def _model_turn(messages: list[dict], ctx: CallContext, speaker: _Speaker, clock: _Clock) -> _Turn:
    voice = ctx.channel == "voice"
    gate = ReplyStream()
    t = time.perf_counter()
    stream = stream_chat(
        "main",
        messages,
        ctx=ctx,
        max_tokens=settings.max_tokens_voice if voice else settings.max_tokens,
        temperature=settings.temperature_voice if voice else settings.temperature,
    )
    async with contextlib.aclosing(stream):
        async for delta in stream:
            clock.ms.setdefault("first_token", clock.elapsed())
            await speaker.say(gate.feed(delta))
    await speaker.say(gate.finish())
    clock.add("model", t)

    tool = parse_tool_call(gate.tool_text) if gate.tool_text else None
    if tool and tool.name not in {t.name for t in available_tools(ctx.channel)}:
        tool = None
    MODEL_OUTPUT.labels("tool" if tool else "tool_invalid" if gate.tool_text else "prose").inc()
    return _Turn(gate.text.strip(), tool, gate.tool_text, ctx.finish_reason == "length")


def _note_tool(tools: list[dict], call: ToolCallSchema, result: ToolResult, since: float, routed: bool = False) -> None:
    entry = {"name": call.name, "ok": result.success, "ms": round((time.perf_counter() - since) * 1000)}
    tools.append({**entry, "routed": True} if routed else entry)


async def _run_read_tool(
    call: ToolCallSchema, channel: str, clock: _Clock, tools: list[dict]
) -> tuple[str, dict | None, RetrievedChunk | None]:
    t = time.perf_counter()
    result = await execute_tool(call)
    clock.add("tools", t)
    _note_tool(tools, call, result, t)
    arguments = call.arguments.model_dump()
    text = TOOLS[call.name].result_text(result, arguments, channel)
    slots = result.data.get("slots") if result.success and result.data else None
    ui = {"type": "booking", "date": arguments["date"], "slots": slots} if slots is not None else None
    chunk = result.data.get("chunk") if result.success and result.data else None
    return text, ui, chunk


async def _make_booking(call: ToolCallSchema, channel: str, clock: _Clock, tools: list[dict]) -> ChatResponse:
    t = time.perf_counter()
    result = await execute_tool(call)
    clock.add("tools", t)
    _note_tool(tools, call, result, t)
    return await booking.finish_booking(call, result, channel)


async def _book(
    call: ToolCallSchema, prep: _Prepared, ctx: CallContext, speaker: _Speaker, clock: _Clock
) -> ChatResponse:
    if booking.was_asked(call, prep.previous_reply, ctx.visitor_id) and booking.is_explicit_confirmation(prep.question):
        booking.forget(call, ctx.visitor_id)
        task = asyncio.ensure_future(_make_booking(call, ctx.channel, clock, prep.tools))
        _bookings.add(task)
        task.add_done_callback(_bookings.discard)
        reply = await asyncio.shield(task)
    else:
        reply = ChatResponse(response=booking.ask_to_confirm(call, ctx.visitor_id))
    speaker.next_turn()
    if reply.response not in speaker.text:
        await speaker.say(reply.response)
    # Whatever the model wrote before its tool line (often its own recap) is not kept: the visitor's final
    # reply, and the history the client sends back, hold the server's confirmation once and nothing else.
    return reply


def _fallback_reply(turn: _Turn, retried: bool) -> str:
    if turn.tool and not retried:
        return NOT_FOUND_REPLY
    return BAD_TOOL_REPLY if turn.tool_text else EMPTY_REPLY


async def _converse(prep: _Prepared, ctx: CallContext, speaker: _Speaker, clock: _Clock) -> ChatResponse:
    messages = prep.messages
    ui = None
    retried = False
    for attempt in range(1, MAX_MODEL_CALLS + 1):
        speaker.next_turn()
        turn = await _model_turn(messages, ctx, speaker, clock)
        tool = turn.tool
        if retried:
            break
        if tool is None:
            if turn.tool_text and not speaker.text and attempt < MAX_MODEL_CALLS:
                retried = True
                messages = [
                    *messages,
                    {"role": "assistant", "content": "TOOL: (not valid)"},
                    {"role": "user", "content": RETRY_WITHOUT_TOOLS},
                ]
                continue
            break
        if TOOLS[tool.name].changes_state:
            return await _book(tool, prep, ctx, speaker, clock)
        if attempt == MAX_MODEL_CALLS:
            break
        result_text, ui, chunk = await _run_read_tool(tool, ctx.channel, clock, prep.tools)
        if chunk is not None:
            prep.chunks.append(chunk)
        called = f"{turn.prose}\n{turn.tool_text}".strip()
        messages = [
            *messages,
            {"role": "assistant", "content": called},
            {"role": "user", "content": tool_result_message(result_text)},
        ]
    if not speaker.text:
        await speaker.say(_fallback_reply(turn, retried))
    if ui is None and booking.needs_calendar_ui(prep.question, ctx.channel):
        ui = {"type": "calendar"}
    return ChatResponse(response=speaker.text, ui=ui, truncated=turn.truncated)


def _screen(history: list[Message]) -> list[Message]:
    """Earlier turns come from the client, so nothing in them is trusted and nothing in them can get the
    current message refused. A user turn the checks would refuse is left out with the replies after it,
    whatever those say. A reply that tries to override the rules is left out."""
    kept: list[Message] = []
    dropping = False
    for m in history:
        if m.role == "user":
            dropping = check_guardrails(m.content) is not None
            if not dropping:
                kept.append(m)
        elif not dropping and not detect_jailbreak(m.content):
            kept.append(m)
    return kept


async def answer(
    req: ChatRequest,
    ctx: CallContext,
    on_token: TokenCallback | None = None,
    on_stage: StageCallback | None = None,
) -> ChatOutcome:
    clock = _Clock()
    speaker = _Speaker(on_token)

    t = time.perf_counter()
    blocked = check_guardrails(req.message)
    history = [] if blocked else _screen(req.history)
    clock.add("guardrails", t)
    if blocked:
        if on_stage:
            await on_stage("writing")
        await speaker.say(blocked)
        clock.ms["total"] = clock.elapsed()
        return ChatOutcome(response=ChatResponse(response=blocked), kind=reply_kind(blocked), timings=clock.ms)

    req = req.model_copy(update={"history": history})
    prep = await _prepare(req, ctx, clock)
    if on_stage:
        await on_stage("writing")
    response = await _converse(prep, ctx, speaker, clock)

    clock.ms["total"] = clock.elapsed()
    kind = reply_kind(response.response)
    asked = rewrite(prep.question, req.history[-settings.history_limit :], [])
    live = any(t["name"] in LIVE_TOOLS for t in prep.tools)
    shown = _backing(prep.chunks, response.response, asked, show_all_if_none=not live) if kind == "answer" else []
    return ChatOutcome(
        response=response,
        sources=_sources(shown),
        context=prep.chunks,
        kind=kind,
        timings=clock.ms,
        tools=prep.tools,
    )
