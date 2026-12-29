"""Checks a pasted job description against his own files.

1. A first model call lists what the text asks for, and says what files can show. Up to 8 of these points are checked.
2. The search finds passages for each point. Only his own files count, and only with one of the words in them.
3. A second model call says for each point what its passages show.
The server throws away every claim that does not name a passage of its own point."""

import asyncio
import json
import logging
import re
import textwrap
import time
from dataclasses import dataclass, field
from itertools import count
from typing import Annotated, Awaitable, Callable, Literal, TypeVar

from py_rust_stemmers import SnowballStemmer
from pydantic import AfterValidator, BaseModel
from starlette.concurrency import run_in_threadpool

from src.indexing.cards import NOT_HIS
from src.llm.llm_client import CallContext, complete_chat
from src.prompts.match_prompts import ONLY_JSON, check_messages, read_messages
from src.retrieval.retriever import RetrievedChunk, repo_names, retrieve
from src.utils.clock import Clock
from src.utils.guardrails import detect_jailbreak

logger = logging.getLogger(__name__)

DEADLINE_S = 60
MAX_POINTS = 8
MAX_ASK = 5
# With these limits two matches at the same time fit into the tokens a minute that the gateway gives Diablo.
READ_MAX_TOKENS = 700
CHECK_MAX_TOKENS = 3000
PASSAGE_CHARS = 500
PASSAGES_PER_POINT = 3
SEARCHED_PER_POINT = 8
MAX_LINE_CHARS = 160

NO_PROOF = "Nothing in the files that were found shows this."

# The prompt leaves private matters out. This catches a model that lists one anyway.
_PRIVATE = set(
    "age religion caste gender male female married unmarried marital nationality pregnant disability".split()
)
_WORD = re.compile(r"[\w+#]+")
_STEMMER = SnowballStemmer("english")

StageCallback = Callable[[str], Awaitable[None]]
Reply = TypeVar("Reply")


class MatchFailed(Exception):
    """The match ended without a result. The code says why."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _one_line(text: str) -> str:
    return textwrap.shorten(re.sub("[*`]", "", text), MAX_LINE_CHARS, placeholder="…")


_Line = Annotated[str, AfterValidator(_one_line)]


class _Point(BaseModel):
    point: _Line
    words: list[str] = []
    in_files: bool


class _Job(BaseModel):
    """The JSON of the first call."""

    points: list[_Point]


class _Result(BaseModel):
    point: int
    verdict: Literal["backed", "partly", "none"]
    passages: list[int] = []
    reason: _Line


class _Results(BaseModel):
    """The JSON of the second call."""

    results: list[_Result]


@dataclass
class CheckedPoint:
    """A point has no proof until the model names a passage for it."""

    text: str
    words: list[str]
    # What the search found, by number. The numbers run on from one point to the next.
    passages: dict[int, RetrievedChunk] = field(default_factory=dict)
    verdict: str = "none"
    reason: str = NO_PROOF
    proof: list[RetrievedChunk] = field(default_factory=list)


@dataclass
class MatchOutcome:
    points: list[CheckedPoint]
    # Files could show these too, but they came after the first 8.
    not_checked: list[str]
    ask: list[str]
    timings: dict[str, int]


class _Model:
    """Asks for JSON. A reply that cannot be used is asked for once more, once in a whole match."""

    def __init__(self, ctx: CallContext):
        self._ctx = ctx
        self._retried = False

    async def ask(self, alias: str, messages: list[dict], read: Callable[[dict], Reply], max_tokens: int) -> Reply:
        text = await complete_chat(alias, messages, ctx=self._ctx, max_tokens=max_tokens, temperature=0)
        try:
            return read(_json(text))
        except (ValueError, KeyError) as e:
            logger.warning("match: a reply of %d characters cannot be used (%s)", len(text), type(e).__name__)
        if self._retried:
            raise MatchFailed("bad_reply")
        self._retried = True
        *before, last = messages
        again = {**last, "content": f"{last['content']}\n\n{ONLY_JSON}"}
        return await self.ask(alias, [*before, again], read, max_tokens)


def _json(text: str) -> dict:
    """The first JSON object after any thinking. A code fence or text around it does no harm."""
    body = text.rsplit("</think>", 1)[-1]
    found, _ = json.JSONDecoder().raw_decode(body[body.index("{") :])
    return found


def _stems(text: str) -> set[str]:
    """The words of the text without their endings, so "caching" and "cache" are the same."""
    return {_STEMMER.stem_word(word) for word in _WORD.findall(text.lower())}


def _allowed(line: str) -> bool:
    """False for a line without a word, a private matter, or an order to the model that was hidden in the text."""
    words = set(_WORD.findall(line.lower()))
    return bool(words) and not words & _PRIVATE and not detect_jailbreak(line)


def _find_passages(point: CheckedPoint) -> list[RetrievedChunk]:
    """The search always finds something, so a passage without one of the words is dropped."""
    wanted = [stems for word in point.words if (stems := _stems(word))]
    kept = []
    for chunk in retrieve(" ".join([*point.words, point.text]), top_k=SEARCHED_PER_POINT):
        text = chunk.as_context()
        there = _stems(text[:PASSAGE_CHARS])
        if chunk.origin == "own" and NOT_HIS not in text and any(words <= there for words in wanted):
            kept.append(chunk)
    return kept[:PASSAGES_PER_POINT]


def _look_up(points: list[CheckedPoint]) -> None:
    if not repo_names():
        raise LookupError("the index is empty")  # It would read like "he has done none of this".
    numbers = count(1)
    for point in points:
        point.passages = {next(numbers): chunk for chunk in _find_passages(point)}


async def _search(points: list[CheckedPoint]) -> None:
    try:
        await run_in_threadpool(_look_up, points)
    except Exception as e:
        logger.exception("match: the search failed")
        raise MatchFailed("search_unavailable") from e


async def _judge(model: _Model, points: list[CheckedPoint]) -> None:
    """Asks about the points that have passages, and keeps a verdict only when it names one of them."""
    asked = [p for p in points if p.passages]
    if not asked:
        return

    def read(reply: dict) -> list[_Result]:
        results = {r.point: r for r in _Results.model_validate(reply).results}
        return [results[n] for n in range(1, len(asked) + 1)]  # A point the model left out is a KeyError.

    shown = [(p.text, {n: c.as_context()[:PASSAGE_CHARS] for n, c in p.passages.items()}) for p in asked]
    results = await model.ask("main", check_messages(shown), read, CHECK_MAX_TOKENS)
    for point, result in zip(asked, results):
        proof = [chunk for number, chunk in point.passages.items() if number in result.passages]
        if proof and result.verdict != "none":
            point.verdict, point.reason, point.proof = result.verdict, result.reason, proof


async def _match(text: str, ctx: CallContext, on_stage: StageCallback) -> MatchOutcome:
    clock, model = Clock(), _Model(ctx)

    t = time.perf_counter()
    job = await model.ask("small", read_messages(text), _Job.model_validate, READ_MAX_TOKENS)
    clock.add("read", t)
    # A point that the text repeats is checked once.
    listed = {p.point.lower(): p for p in job.points if _allowed(p.point)}.values()
    in_files = [p for p in listed if p.in_files]
    points = [CheckedPoint(p.point, p.words or [p.point]) for p in in_files[:MAX_POINTS]]
    not_checked = [p.point for p in in_files[MAX_POINTS:]]
    ask = [p.point for p in listed if not p.in_files][:MAX_ASK]

    if points:
        await on_stage("searching")
        t = time.perf_counter()
        await _search(points)
        clock.add("retrieve", t)

        await on_stage("checking")
        t = time.perf_counter()
        await _judge(model, points)
        clock.add("check", t)
    clock.ms["total"] = clock.elapsed()
    return MatchOutcome(points, not_checked, ask, clock.ms)


async def match(text: str, ctx: CallContext, on_stage: StageCallback) -> MatchOutcome:
    try:
        async with asyncio.timeout(DEADLINE_S):
            return await _match(text, ctx, on_stage)
    except TimeoutError as e:
        raise MatchFailed("timeout") from e
