"""Checks a pasted job description against his own files.

1. The small model takes up to 8 points out of the text, each with the words to look for.
2. The search finds passages for each point. Only his own files count, and only with one of the words in them.
3. The main model says for each point what its passages show.
The server throws away every claim that does not name a passage of its own point."""

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from itertools import count
from typing import Annotated, Any, Awaitable, Callable, TypeVar

from py_rust_stemmers import SnowballStemmer
from pydantic import AfterValidator, BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from src.indexing.cards import NOT_HIS
from src.llm.llm_client import CallContext, complete_chat
from src.prompts.match_prompts import MAX_ASK, MAX_POINTS, ONLY_JSON, check_messages, read_messages
from src.retrieval.retriever import RetrievedChunk, repo_names, retrieve
from src.utils.clock import Clock
from src.utils.guardrails import detect_jailbreak

logger = logging.getLogger(__name__)

DEADLINE_S = 60
READ_MAX_TOKENS = 1000
CHECK_MAX_TOKENS = 3000
MAX_WORDS = 3
SEARCHED_PER_POINT = 8
PASSAGES_PER_POINT = 3
# All passages share this many characters, so the second prompt stays small for a job with eight points too.
PASSAGES_CHARS = 10_000
MAX_PASSAGE_CHARS = 600
MAX_POINT_CHARS = 100
MAX_REASON_CHARS = 160

NOT_A_JOB = (
    "This does not read like a job description, so nothing was checked. "
    "Paste the text of a job post, or a list of the skills you are looking for."
)
NO_PROOF = "Nothing in the files that were found shows this."
NO_REASON = "The linked files show this."

# Private matters the way a job post asks for them ("unmarried", "age limit 28").
_PRIVATE = re.compile(
    r"\b(?:(?:un)?married|marital|religion|caste|gender|nationality|pregnan\w+)\b"
    r"|\b(?:hindu|muslim|christian|sikh|jain|jewish|buddhist|male|female)s?\b"
    r"|^age$|\bage[ds]?\s*(?::|limit|group|below|under|above|over|between|up to|\d)|\b(?:maximum|max|minimum|min|upper) age\b"
    r"|\b(?:under|below|over|above|up to) (?:1[89]|[2-5]\d)(?: years?)?$|\b\d+ years? old$"
    r"|\bfamily (?:commitments?|background|status)\b"
    r"|^healthy$|\bgood (?:physical |mental )?health\b|\b(?:medically|physically) fit\b|\bno disabilit",
    re.IGNORECASE,
)
_STEMMER = SnowballStemmer("english")
_WORD = re.compile(r"[\w+#]+")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"(?:https?://|www\.)\S+")

StageCallback = Callable[[str], Awaitable[None]]
Reply = TypeVar("Reply")
# For each point its passages by their number. The numbers run on from one point to the next.
Found = dict[str, dict[int, RetrievedChunk]]


class MatchFailed(Exception):
    """The match ended without a result. The code says why."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _plain(text: str, limit: int) -> str:
    """One line without Markdown marks and web addresses, cut at a word."""
    line = _URL.sub("", _LINK.sub(r"\1", text[:1000])).replace("**", "").replace("`", "")
    line = " ".join(line.split()).lstrip("-*# ")
    return line if len(line) <= limit else line[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _allowed(text: str) -> bool:
    return bool(text) and not _PRIVATE.search(text) and not detect_jailbreak(text)


# Texts the model wrote are cleaned when they are read, so nothing after this has to think about it.
_Short = Annotated[str, AfterValidator(lambda text: _plain(text, MAX_POINT_CHARS))]
_Reason = Annotated[str, AfterValidator(lambda text: _plain(text, MAX_REASON_CHARS))]


class _FromModel(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _null_is_left_out(cls, data: Any) -> Any:
        return {k: v for k, v in data.items() if v is not None} if isinstance(data, dict) else data


class _Point(_FromModel):
    point: _Short
    words: list[_Short] = Field(default_factory=list)

    def look_for(self) -> list[str]:
        """The words of which a passage has to have one."""
        return [word for word in self.words if word][:MAX_WORDS] or [self.point]


class _Job(_FromModel):
    points: list[_Point] = Field(default_factory=list)
    ask: list[_Short] = Field(default_factory=list)

    def to_check(self) -> list[_Point]:
        points = {p.point: p for p in self.points if _allowed(p.point)}
        return list(points.values())[:MAX_POINTS]

    def to_ask(self) -> list[str]:
        return list(dict.fromkeys(filter(_allowed, self.ask)))[:MAX_ASK]


class _Result(_FromModel):
    point: int = 0
    verdict: str = "none"
    passages: list[Any] = Field(default_factory=list)
    reason: _Reason = ""


class _Results(_FromModel):
    results: list[_Result]

    def for_points(self, n: int) -> list[_Result]:
        """One result for each of n points, in order. ValueError when one is missing: silence is not "no proof"."""
        first = {r.point: r for r in reversed(self.results)}
        if missing := set(range(1, n + 1)) - set(first):
            raise ValueError(f"no result for {len(missing)} of {n} points")
        return [first[number] for number in range(1, n + 1)]


@dataclass
class CheckedPoint:
    text: str
    verdict: str
    reason: str
    proof: list[RetrievedChunk] = field(default_factory=list)


@dataclass
class MatchOutcome:
    points: list[CheckedPoint] = field(default_factory=list)
    ask: list[str] = field(default_factory=list)
    message: str | None = None
    passages: list[RetrievedChunk] = field(default_factory=list)
    timings: dict[str, int] = field(default_factory=dict)


class _Model:
    """Asks for JSON. A reply that cannot be used is asked for once more, once in a whole match."""

    def __init__(self, ctx: CallContext):
        self._ctx = ctx
        self._retried = False

    async def ask(self, alias: str, messages: list[dict], read: Callable[[dict], Reply], max_tokens: int) -> Reply:
        while True:
            text = await complete_chat(alias, messages, ctx=self._ctx, max_tokens=max_tokens, temperature=0)
            try:
                return read(_json(text))
            except ValueError as e:
                logger.warning("match: a reply of %d characters cannot be used (%s)", len(text), type(e).__name__)
                if self._retried:
                    raise MatchFailed("bad_reply") from None
            self._retried = True
            *before, last = messages
            messages = [*before, {**last, "content": f"{last['content']}\n\n{ONLY_JSON}"}]


def _json(text: str) -> dict:
    """The first JSON object after any thinking. A code fence or text around it does no harm."""
    body = text.rsplit("</think>", 1)[-1]
    found, _ = json.JSONDecoder().raw_decode(body[body.index("{") :])
    return found


def _without_orders(text: str) -> str:
    """The pasted text without empty lines and without the sentences that give a model orders."""
    lines = (re.split(r"(?<=[.!?]\s)", " ".join(line.split())) for line in text.splitlines())
    kept = ("".join(s for s in sentences if not detect_jailbreak(s)) for sentences in lines)
    return "\n".join(line for line in kept if line)


def _stems(text: str) -> set[str]:
    """The words of the text without their endings, so "caching" and "cache" are the same."""
    return {_STEMMER.stem_word(word) for word in _WORD.findall(text.lower())}


def _has_one_of(words: list[str], text: str) -> bool:
    there = _stems(text)
    return any(_stems(word) <= there for word in words)


def _passages(point: _Point) -> list[RetrievedChunk]:
    """The best passages for a point. The search always finds something, so a passage without the words is dropped."""
    words = point.look_for()
    kept: dict[str, RetrievedChunk] = {}
    for chunk in retrieve(" ".join([*words, point.point]), top_k=SEARCHED_PER_POINT):
        text = chunk.as_context()
        if chunk.origin == "own" and NOT_HIS not in text and _has_one_of(words, text):
            kept.setdefault(chunk.text, chunk)  # The same text in two repos is one passage.
    return list(kept.values())[:PASSAGES_PER_POINT]


def _look_up(points: list[_Point]) -> Found:
    if not repo_names():
        raise LookupError("the index is empty")  # It would read like "he has done none of this".
    numbers = count(1)
    return {p.point: {next(numbers): chunk for chunk in _passages(p)} for p in points}


async def _search(points: list[_Point]) -> Found:
    try:
        return await run_in_threadpool(_look_up, points)
    except Exception as e:
        logger.exception("match: the search failed")
        raise MatchFailed("search_unavailable") from e


def _checked(point: str, result: _Result, mine: dict[int, RetrievedChunk]) -> CheckedPoint:
    """The model's verdict, when a passage that was found for this point carries it."""
    verdict = result.verdict.lower()
    reason = result.reason if " " in result.reason else ""  # "Backed." says nothing.
    if verdict not in ("backed", "partly"):
        return CheckedPoint(point, "none", reason or NO_PROOF)
    used = {str(number) for number in result.passages}
    proof = [chunk for number, chunk in mine.items() if str(number) in used]
    if not proof:
        return CheckedPoint(point, "none", NO_PROOF)
    return CheckedPoint(point, verdict, reason or NO_REASON, proof)


async def _judge(model: _Model, found: Found) -> list[CheckedPoint]:
    """The model is asked about the points that have passages. The others have no proof."""
    to_judge = {point: mine for point, mine in found.items() if mine}
    results: dict[str, _Result] = {}
    if to_judge:
        size = min(MAX_PASSAGE_CHARS, PASSAGES_CHARS // sum(map(len, to_judge.values())))
        shown = {p: {n: chunk.as_context()[:size] for n, chunk in mine.items()} for p, mine in to_judge.items()}
        replies = await model.ask(
            "main",
            check_messages(shown),
            lambda reply: _Results.model_validate(reply).for_points(len(shown)),
            CHECK_MAX_TOKENS,
        )
        results = dict(zip(to_judge, replies))
    return [_checked(point, results.get(point, _Result()), mine) for point, mine in found.items()]


async def _match(text: str, ctx: CallContext, on_stage: StageCallback) -> MatchOutcome:
    clock, model = Clock(), _Model(ctx)
    outcome = MatchOutcome(timings=clock.ms)

    t = time.perf_counter()
    job = await model.ask("small", read_messages(_without_orders(text)), _Job.model_validate, READ_MAX_TOKENS)
    clock.add("read", t)
    points = job.to_check()

    if points:
        outcome.ask = job.to_ask()
        await on_stage("searching")
        t = time.perf_counter()
        found = await _search(points)
        outcome.passages = [chunk for mine in found.values() for chunk in mine.values()]
        clock.add("retrieve", t)

        await on_stage("checking")
        t = time.perf_counter()
        outcome.points = await _judge(model, found)
        clock.add("check", t)
    else:
        outcome.message = NOT_A_JOB
    clock.ms["total"] = clock.elapsed()
    return outcome


async def match(text: str, ctx: CallContext, on_stage: StageCallback) -> MatchOutcome:
    try:
        async with asyncio.timeout(DEADLINE_S):
            return await _match(text, ctx, on_stage)
    except TimeoutError as e:
        raise MatchFailed("timeout") from e
