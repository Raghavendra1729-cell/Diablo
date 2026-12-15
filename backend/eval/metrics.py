import math
import re
from pathlib import Path

import yaml

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
THRESHOLD_STEPS = [round(0.50 + 0.05 * i, 2) for i in range(7)]

STOPWORDS = set(
    "the and for are was were this that with from have has had not but you your his her its our their "
    "they them what which who whom how when where why can could would should will also into onto than "
    "then there here about over under been being does did doing any all one more most some such only "
    "very just use used using uses while each other these those may might per via".split()
)


def first_hit_rank(got: list[tuple[str, str]], expected: list[tuple[str, str]]) -> int | None:
    for i, key in enumerate(got):
        if key in expected:
            return i + 1
    return None


def hit_rate_and_mrr(ranks: list[int | None]) -> tuple[float, float]:
    if not ranks:
        return 0.0, 0.0
    hits = sum(1 for r in ranks if r is not None)
    mrr = sum(1 / r for r in ranks if r is not None)
    return hits / len(ranks), mrr / len(ranks)


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = hits / n
    scale = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / scale
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / scale
    return max(0.0, centre - half), min(1.0, centre + half)


def group_stats(ranks: list[int | None]) -> dict:
    hits = sum(1 for r in ranks if r is not None)
    hit_rate, mrr = hit_rate_and_mrr(ranks)
    return {"n": len(ranks), "hits": hits, "hit_rate": hit_rate, "ci": list(wilson(hits, len(ranks))), "mrr": mrr}


def refusal_table(answerable_scores: list[float], unanswerable_scores: list[float]) -> list[dict]:
    return [
        {
            "threshold": t,
            "refused_unanswerable": sum(1 for s in unanswerable_scores if s < t),
            "unanswerable": len(unanswerable_scores),
            "false_refusals": sum(1 for s in answerable_scores if s < t),
            "answerable": len(answerable_scores),
        }
        for t in THRESHOLD_STEPS
    ]


def content_words(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9_]+", text.lower())
    return {w for w in words if len(w) >= 3 and w not in STOPWORDS}


def split_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if s.strip()]


def sentence_supported(sentence: str, chunk_texts: list[str]) -> bool:
    words = content_words(sentence)
    return any(len(words & content_words(t)) >= 0.6 * len(words) for t in chunk_texts)


def groundedness(answer: str, chunk_texts: list[str], is_supported=None) -> float | None:
    """Share of checked sentences that are supported; None when no sentence is long enough to check."""
    checked = [s for s in split_sentences(answer) if len(content_words(s)) >= 4]
    if not checked:
        return None
    ok = is_supported or (lambda s: sentence_supported(s, chunk_texts))
    return sum(1 for s in checked if ok(s)) / len(checked)


def fact_recall(answer: str, facts: list[str]) -> float | None:
    if not facts:
        return None
    low = answer.lower()
    return sum(1 for f in facts if f.lower() in low) / len(facts)


def load_golden() -> list[dict]:
    return yaml.safe_load((EVAL_DIR / "golden.yaml").read_text())


def load_thresholds() -> dict:
    return yaml.safe_load((EVAL_DIR / "thresholds.yaml").read_text())


def check_gate(values: dict[str, float], minimums: dict[str, float]) -> list[str]:
    """minimums keys are min_<metric>; returns one message per failed check."""
    failed = []
    for key, minimum in minimums.items():
        name = key.removeprefix("min_")
        if values[name] < minimum:
            failed.append(f"{name} {values[name]:.3f} is under the minimum {minimum}")
    return failed
