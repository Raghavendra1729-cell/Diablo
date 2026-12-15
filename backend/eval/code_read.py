import asyncio

from eval.metrics import group_stats, load_golden
from src.retrieval.code_reader import read_for_question, with_code
from src.retrieval.retriever import RetrievedChunk, search_for_answer
from src.vectordb import vector_store


def stored_card(repo: str, path: str) -> RetrievedChunk | None:
    p = vector_store.stored_file(repo, path)
    if p is None:
        return None
    return RetrievedChunk(repo, path, p["sha"], 1, p["end_line"], "file_card", p["text"], 0.0, 1, p["origin"])


async def direct_hit(q: dict) -> bool:
    first = q["expected"][0]
    card = stored_card(first["repo"], first["path"])
    if card is None:
        return False
    read = await read_for_question(card, q["question"])
    return read is not None and q["expected_fact"].lower() in read.text.lower()


async def end_to_end_hit(q: dict) -> bool:
    chunks = await with_code(search_for_answer(q["question"]), q["question"])
    return any(c.kind == "code" and q["expected_fact"].lower() in c.text.lower() for c in chunks)


async def _run() -> dict:
    asked = [q for q in load_golden() if q.get("expected_fact")]
    out = {}
    for name, check in (("direct", direct_hit), ("end_to_end", end_to_end_hit)):
        hits = [await check(q) for q in asked]
        out[name] = group_stats([1 if hit else None for hit in hits])
        out[name].pop("mrr")
        out[name]["missed"] = [q["id"] for q, hit in zip(asked, hits) if not hit]
    return out


def run() -> dict:
    return asyncio.run(_run())
