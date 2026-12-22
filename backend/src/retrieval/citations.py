"""Decides which retrieved chunks are shown as sources under an answer and formats them for the response."""

import re

from src.retrieval.names import repos_mentioned_in
from src.retrieval.retriever import RetrievedChunk

NOTE_OWN_TERMS = 3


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


def backing(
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


def sources_for(chunks: list[RetrievedChunk]) -> list[dict]:
    seen, sources = set(), []
    for c in chunks:
        key = (c.repo, c.path, c.start_line, c.end_line)
        if key not in seen:
            seen.add(key)
            sources.append(_source(c))
    return sources
