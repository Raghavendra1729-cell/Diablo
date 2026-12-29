import re
import time
from dataclasses import dataclass
from urllib.parse import quote

from src.config import settings
from src.embeddings import embedder
from src.retrieval.names import repos_named_in
from src.vectordb import vector_store

STRATEGIES = ("dense", "sparse", "hybrid")
REPO_NAMES_TTL_S = 60
RRF_K = 2
HYBRID_CANDIDATES = 2
MIN_PARTS = 3
MAX_PARTS = 6
MAX_MULTI_PART_CHUNKS = 8
_LEAD_IN = re.compile(r"^[^:?\n]{0,40}:\s+")
_NUMBERED = re.compile(r"(?:^|\s)\(?\d{1,2}[).:]\s+")

_repo_names_cache: tuple[float, list[str]] | None = None


PROFILE_LABEL = "His own notes about himself, the authority on facts about him"
_FAKE_PROFILE_LABEL = re.compile(r"\[\s*(his\s+own\s+notes\s+about\s+himself)", re.IGNORECASE)
# The two headings only the server writes. Text from a repo must not look like them.
_FAKE_LIVE_LABEL = re.compile(r"\b(live|index)\s+(data|info)\b", re.IGNORECASE)
# Old READMEs carry his personal email and an old resume link. Contact and the latest resume are on LinkedIn,
# so the model never sees either.
_PRIVATE_CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b|https?://(?:drive|docs)\.google\.com/\S*|(?:drive|docs)\.google\.com/\S*",
    re.IGNORECASE,
)
LINKEDIN_NOTE = "(see his LinkedIn)"


@dataclass
class RetrievedChunk:
    repo: str
    path: str
    sha: str
    start_line: int
    end_line: int
    kind: str
    text: str
    score: float
    rank: int
    origin: str = "own"

    @property
    def url(self) -> str:
        if self.kind == "repo_card":
            return f"https://github.com/{self.repo}"
        # GitHub shows Markdown as a page without line numbers, unless the link asks for the plain text.
        plain = "?plain=1" if self.path.lower().endswith((".md", ".mdx")) else ""
        lines = f"#L{self.start_line}-L{self.end_line}"
        return f"https://github.com/{self.repo}/blob/{self.sha}/{quote(self.path)}{plain}{lines}"

    @property
    def short_repo(self) -> str:
        return self.repo.rsplit("/", 1)[-1]

    @property
    def label(self) -> str:
        where = f"{self.short_repo}/{self.path}"
        lines = f"{where} lines {self.start_line}-{self.end_line}"
        label = {
            "profile": PROFILE_LABEL,
            "repo_card": f"Repo card: {self.short_repo}",
            "file_card": f"File card: {where}",
            "code": f"Code: {lines}",
        }.get(self.kind, f"Doc: {lines}")
        if self.origin == "third_party":
            label += ", text written by or about other people, not about him"
        return label

    def as_context(self) -> str:
        text = self.text
        if self.kind != "profile":
            text = _FAKE_LIVE_LABEL.sub(r"\1-\2", _FAKE_PROFILE_LABEL.sub(r"(\1", text))
        text = _PRIVATE_CONTACT.sub(LINKEDIN_NOTE, text)
        return f"[{self.label}]\n{text}"


def repo_names() -> list[str]:
    """Full repo names in the index. Cached for a minute."""
    global _repo_names_cache
    now = time.monotonic()
    if _repo_names_cache is None or now - _repo_names_cache[0] > REPO_NAMES_TTL_S:
        _repo_names_cache = (now, vector_store.repo_names())
    return _repo_names_cache[1]


def forget_repo_names() -> None:
    global _repo_names_cache
    _repo_names_cache = None


def known_repo_count() -> int | None:
    """How many repos the last search looked in, without asking Qdrant. None before the first look."""
    return len(_repo_names_cache[1]) if _repo_names_cache else None


def resolve_repo(name: str) -> str | None:
    """Full repo name for a full or short name, ignoring case."""
    wanted = name.strip().lower()
    for full in repo_names():
        if wanted in (full.lower(), full.rsplit("/", 1)[-1].lower()):
            return full
    return None


def _search(query: str, top_k: int, strategy: str, repo: str | None, kind: str | None = None):
    named = repos_named_in(query, repo_names())
    flt = vector_store.make_filter(repo, [*named, repo] if repo else named, kind)
    if strategy == "dense":
        return vector_store.search_dense(embedder.embed_query(query), top_k, flt)
    if strategy == "sparse":
        return vector_store.search_sparse(embedder.embed_query_sparse(query), top_k, flt)
    candidates = HYBRID_CANDIDATES * top_k
    fused = rrf_fuse(
        vector_store.search_dense(embedder.embed_query(query), candidates, flt),
        vector_store.search_sparse(embedder.embed_query_sparse(query), candidates, flt),
    )
    return fused[:top_k]


def rrf_fuse(*rankings):
    """Reciprocal rank fusion done here rather than in Qdrant, whose order for tied
    scores changed from run to run and made the eval gate flaky."""
    scores: dict = {}
    points: dict = {}
    for ranking in rankings:
        for rank, point in enumerate(ranking, start=1):
            scores[point.id] = scores.get(point.id, 0.0) + 1.0 / (RRF_K + rank)
            points.setdefault(point.id, point)
    order = sorted(scores, key=lambda pid: (-scores[pid], str(pid)))
    return [points[pid].model_copy(update={"score": scores[pid]}) for pid in order]


def _to_chunks(points) -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            repo=p.payload["repo"],
            path=p.payload["path"],
            sha=p.payload["sha"],
            start_line=p.payload["start_line"],
            end_line=p.payload["end_line"],
            kind=p.payload["kind"],
            text=p.payload["text"],
            score=p.score,
            rank=i + 1,
            origin=p.payload.get("origin", "own"),
        )
        for i, p in enumerate(points)
    ]


def retrieve(
    query: str,
    *,
    top_k: int | None = None,
    strategy: str = "hybrid",
    repo: str | None = None,
    kind: str | None = None,
) -> list[RetrievedChunk]:
    """repo is a full repo name to restrict the search to. Items written by other people only
    come back when the query names their repo, or when repo is that repo."""
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}")
    return _to_chunks(_search(query, top_k or settings.top_k, strategy, repo, kind))


def file_cards_in(repo: str, query: str, limit: int) -> list[RetrievedChunk]:
    """Cards of one repo ranked by the words of the query. Plain words find a file better than meaning does."""
    return _to_chunks(vector_store.search_sparse_file_cards(embedder.embed_query_sparse(query), repo, limit))


def question_parts(query: str) -> list[str]:
    """The separate questions of a message like "1) ... 2) ... 3) ..." or "...? ...? ...?"."""
    numbered = _NUMBERED.split(query)
    pieces = numbered[1:] if len(numbered) > 1 else re.split(r"\?\s+|\n+", _LEAD_IN.sub("", query, count=1))
    return [p.strip(" ,;") for p in pieces if len(p.split()) >= 2]


def _one_search(query: str, top_k: int) -> list[RetrievedChunk]:
    chunks = retrieve(query, top_k=top_k)
    if not chunks or any(c.kind == "profile" for c in chunks):
        return chunks
    note = retrieve(query, top_k=1, kind="profile")
    return [*chunks[: top_k - 1], *note] if note else chunks


def search_for_answer(query: str) -> list[RetrievedChunk]:
    """Repo files often outrank his own notes, even for a question the notes answer ("what's his email"), so
    when none of the top results is from his notes, his best note takes the last place. A message with three
    to six questions is searched one question at a time, taking the best results of each in turn, because one
    search over all of them found chunks for only some of the parts. More than six is one search, as before, so
    a message full of question marks cannot make dozens of searches."""
    parts = question_parts(query)
    if not MIN_PARTS <= len(parts) <= MAX_PARTS:
        return _one_search(query, settings.top_k)
    budget = min(max(settings.top_k, 2 * len(parts)), MAX_MULTI_PART_CHUNKS)
    found = [_one_search(part, settings.top_k) for part in parts]
    merged: list[RetrievedChunk] = []
    seen = set()
    for rank in range(settings.top_k):
        for chunks in found:
            if (
                rank < len(chunks)
                and (key := (chunks[rank].repo, chunks[rank].path, chunks[rank].start_line)) not in seen
            ):
                seen.add(key)
                merged.append(chunks[rank])
    return merged[:budget]
