import argparse
import asyncio
import json
import sys

import httpx
from openai import AsyncOpenAI

import mock_llm
from eval.metrics import (
    RESULTS_DIR,
    check_gate,
    content_words,
    fact_recall,
    groundedness,
    load_thresholds,
    split_sentences,
)
from eval.retrieval import git_sha, load_golden, refuse_dirty
from src.llm import llm_client
from src.schemas import ChatRequest
from src.services import chat_service
from src.utils.guardrails import is_refusal

JUDGE_PROMPT = "Is this sentence supported by these excerpts? Answer yes or no.\n\nSentence: {s}\n\nExcerpts:\n{c}"


def use_mock_model() -> None:
    transport = httpx.ASGITransport(app=mock_llm.app)
    http = httpx.AsyncClient(transport=transport, base_url="http://mock")
    llm_client._clients["gateway"] = AsyncOpenAI(
        base_url="http://mock/v1", api_key="none", http_client=http, max_retries=0
    )


def model_judge(chunk_texts: list[str], ctx):
    async def judge(sentence: str) -> bool:
        prompt = JUDGE_PROMPT.format(s=sentence, c="\n---\n".join(chunk_texts))
        reply = await llm_client.complete_chat(
            "small", [{"role": "user", "content": prompt}], ctx=ctx, max_tokens=5, temperature=0
        )
        return reply.strip().lower().startswith("yes")

    return judge


async def grounded_by_model(answer: str, chunk_texts: list[str], ctx) -> float | None:
    checked = [s for s in split_sentences(answer) if len(content_words(s)) >= 4]
    if not checked:
        return None
    judge = model_judge(chunk_texts, ctx)
    verdicts = [await judge(s) for s in checked]
    return sum(verdicts) / len(checked)


async def run(limit: int | None, judge: str, mock: bool) -> dict:
    questions = load_golden()[:limit]
    scores, facts, declined = [], [], []
    for i, q in enumerate(questions):
        ctx = llm_client.CallContext(request_id=f"req_eval{i:04d}", visitor_id="eval", channel="web")
        outcome = await chat_service.answer(ChatRequest(message=q["question"], channel="web"), ctx)
        text = outcome.response.response or ""
        if not q["answerable"]:
            declined.append(is_refusal(text))
            continue
        chunk_texts = [c.text for c in outcome.context]
        if judge == "model":
            scores.append(await grounded_by_model(text, chunk_texts, ctx))
        else:
            scores.append(groundedness(text, chunk_texts))
        facts.append(fact_recall(text, q["facts"]))
    scored = [s for s in scores if s is not None]
    fact_scores = [f for f in facts if f is not None]
    return {
        "git_sha": git_sha(),
        "model": "mock" if mock else "main (gateway, direct fallback)",
        "judge": judge,
        "n": len(questions),
        "groundedness": sum(scored) / len(scored) if scored else 0.0,
        "fully_grounded": sum(1 for s in scored if s == 1.0) / len(scored) if scored else 0.0,
        "fact_recall": sum(fact_scores) / len(fact_scores) if fact_scores else 0.0,
        "refusal_rate": sum(declined) / len(declined) if declined else 0.0,
    }


def to_markdown(r: dict) -> str:
    rows = [
        ("model", r["model"]),
        ("judge", r["judge"]),
        ("questions", r["n"]),
        ("groundedness (mean)", f"{r['groundedness']:.3f}"),
        ("fully grounded share", f"{r['fully_grounded']:.3f}"),
        ("fact recall", f"{r['fact_recall']:.3f}"),
        ("refusal rate", f"{r['refusal_rate']:.3f}"),
    ]
    return "| metric | value |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in rows) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    parser.add_argument("--judge", choices=["lexical", "model"], default="lexical")
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--no-gate", action="store_true")
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()
    if refuse_dirty(args.allow_dirty):
        return 2
    if args.mock:
        use_mock_model()
        if args.judge == "model":
            print("The judge would be the mock model, which cannot judge. Skipping.")
            return 0
    result = asyncio.run(run(args.limit, args.judge, args.mock))
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "answers.json").write_text(json.dumps(result, indent=2) + "\n")
    (RESULTS_DIR / "answers.md").write_text(to_markdown(result))
    print(to_markdown(result))
    if args.no_gate:
        return 0
    failed = check_gate(
        {k: result[k] for k in ("groundedness", "fully_grounded", "fact_recall", "refusal_rate")},
        load_thresholds()["answers"],
    )
    for msg in failed:
        print("GATE FAILED:", msg)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
