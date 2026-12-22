import asyncio
import logging
from collections import Counter, OrderedDict
from dataclasses import dataclass

from src.embeddings.embedder import identifier_terms
from src.indexing import cards, github
from src.indexing.filters import MAX_FILE_BYTES, looks_like_secret
from src.indexing.github import LOCAL_SHA
from src.retrieval import retriever
from src.retrieval.retriever import RetrievedChunk
from src.vectordb import vector_store

logger = logging.getLogger(__name__)

FETCH_TIMEOUT_S = 3
MAX_READ_LINES = 120
WINDOW_LINES = 80
WINDOW_STEP = 10
CACHE_FILES = 32
READ_COUNT = 2
MIN_SYMBOL_CHARS = 4
READABLE_KINDS = {"file_card", "doc", "profile"}
STOP_WORDS = {"the", "and", "for", "how", "what", "does", "where", "which", "that", "this", "with", "his", "file"}

_cache: OrderedDict[tuple[str, str, str], list[str]] = OrderedDict()


@dataclass
class ReadResult:
    chunk: RetrievedChunk | None = None
    error: str | None = None
    total_lines: int = 0

    def as_text(self) -> str:
        if self.chunk is None:
            return f"Could not read the file: {self.error}"
        return f"{self.chunk.as_context()}\n(file has {self.total_lines} lines)"


async def _fetch_lines(repo: str, sha: str, path: str, size: int | None) -> list[str] | str:
    key = (repo, sha, path)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    if size and size > MAX_FILE_BYTES:
        return "the file is too large"
    try:
        text = await asyncio.wait_for(github.fetch_text(repo, sha, path, MAX_FILE_BYTES), FETCH_TIMEOUT_S)
    except TimeoutError:
        return "GitHub did not answer in time"
    except Exception as e:
        logger.warning("live read of %s/%s failed: %s", repo, path, e)
        return "the file could not be fetched from GitHub"
    if text is None:
        return "the file is not text or is too large"
    if len(text.encode()) > MAX_FILE_BYTES:
        return "the file is too large"
    if looks_like_secret(text):
        return "the file matches the secrets filter"
    lines = text.splitlines()
    if sha != LOCAL_SHA:
        _cache[key] = lines
        if len(_cache) > CACHE_FILES:
            _cache.popitem(last=False)
    return lines


def _lookup(repo_name: str, path: str) -> tuple[str, dict] | str:
    repo = retriever.resolve_repo(repo_name)
    if repo is None:
        return "unknown repository"
    stored = vector_store.stored_file(repo, path)
    if stored is None or stored["kind"] not in READABLE_KINDS:
        return "no such file in the index"
    return repo, stored


async def read_file(repo_name: str, path: str, start_line: int = 1) -> ReadResult:
    found = await asyncio.to_thread(_lookup, repo_name, path)
    if isinstance(found, str):
        return ReadResult(error=found)
    repo, stored = found
    lines = await _fetch_lines(repo, stored["sha"], path, stored.get("size"))
    if isinstance(lines, str):
        return ReadResult(error=lines)
    start = max(1, start_line)
    if start > len(lines):
        return ReadResult(error=f"the file has only {len(lines)} lines")
    end = min(len(lines), start + MAX_READ_LINES - 1)
    chunk = RetrievedChunk(
        repo, path, stored["sha"], start, end, "code", "\n".join(lines[start - 1 : end]), 0.0, 1, stored["origin"]
    )
    return ReadResult(chunk, total_lines=len(lines))


def _question_terms(question: str) -> set[str]:
    return {t for t in identifier_terms(question) if len(t) > 2 and t not in STOP_WORDS}


def _symbol_start(path: str, text: str, question: str) -> int | None:
    asked = set(identifier_terms(question))
    for symbol in cards.symbols(path, text):
        parts = identifier_terms(symbol["name"])
        if len(symbol["name"]) >= MIN_SYMBOL_CHARS and parts and set(parts) <= asked:
            return symbol["line"]
    return None


def _best_window_start(lines: list[str], terms: set[str]) -> int:
    line_terms = [terms & set(identifier_terms(line)) for line in lines]
    best, best_start = 0, 1
    last = len(lines) - WINDOW_LINES
    for start in [*range(0, last, WINDOW_STEP), last]:
        shared = set().union(*line_terms[start : start + WINDOW_LINES])
        if len(shared) > best:
            best, best_start = len(shared), start + 1
    return best_start


async def read_for_question(card: RetrievedChunk, question: str) -> RetrievedChunk | None:
    if card.kind != "file_card":
        return None
    lines = await _fetch_lines(card.repo, card.sha, card.path, None)
    if isinstance(lines, str):
        return None
    start = 1
    if len(lines) > WINDOW_LINES:
        start = _symbol_start(card.path, "\n".join(lines), question) or _best_window_start(
            lines, _question_terms(question)
        )
        start = min(start, len(lines) - WINDOW_LINES + 1)
    end = min(len(lines), start + WINDOW_LINES - 1)
    text = "\n".join(lines[start - 1 : end])
    return RetrievedChunk(card.repo, card.path, card.sha, start, end, "code", text, card.score, card.rank, card.origin)


def _main_repo(chunks: list[RetrievedChunk]) -> str | None:
    repos = Counter(c.repo for c in chunks if c.kind != "profile")
    return repos.most_common(1)[0][0] if repos else None


def _fill_with_cards(chunks: list[RetrievedChunk], question: str) -> list[RetrievedChunk]:
    have = [c for c in chunks if c.kind == "file_card"][:READ_COUNT]
    repo = _main_repo(chunks)
    if len(have) == READ_COUNT or repo is None:
        return chunks
    seen = {(c.repo, c.path) for c in have}
    found = retriever.file_cards_in(repo, question, READ_COUNT + len(have))
    extra = [c for c in found if (c.repo, c.path) not in seen]
    return chunks + extra[: READ_COUNT - len(have)]


async def with_code(chunks: list[RetrievedChunk], question: str) -> list[RetrievedChunk]:
    if not chunks or chunks[0].kind == "profile":
        return chunks
    try:
        result = await asyncio.to_thread(_fill_with_cards, chunks, question)
    except Exception:
        # Looking for more files to read is an extra. If the index cannot be asked, answer from what was found.
        logger.exception("could not look for more file cards")
        result = list(chunks)
    cards_at = [i for i, c in enumerate(result) if c.kind == "file_card"][:READ_COUNT]
    reads = await asyncio.gather(*(read_for_question(result[i], question) for i in cards_at), return_exceptions=True)
    for i, read in zip(cards_at, reads):
        if isinstance(read, RetrievedChunk):
            result[i] = read
    return result
