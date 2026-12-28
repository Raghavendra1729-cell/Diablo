import argparse
import json
import subprocess
import sys
from datetime import date, datetime, timezone

from eval import code_read
from eval.metrics import (
    EVAL_DIR,
    RESULTS_DIR,
    check_gate,
    first_hit_rank,
    group_stats,
    load_golden,
    load_thresholds,
    refusal_table,
)
from src.config import settings
from src.retrieval import retriever
from src.retrieval.names import repos_named_in
from src.retrieval.retriever import retrieve, search_for_answer
from src.vectordb import vector_store

NEEDS = ("profile", "docs", "code")


def git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "describe", "--always", "--dirty"], cwd=EVAL_DIR, capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        return settings.git_sha
    return out.stdout.strip() or settings.git_sha


def refuse_dirty(allow_dirty: bool) -> bool:
    """True when results must not be written because the code under test is not a commit."""
    stamp = git_sha()
    if stamp.endswith("-dirty") and not allow_dirty:
        print(f"Refusing to write results: the working tree is dirty ({stamp}). Commit first or pass --allow-dirty.")
        return True
    return False


def ranks_of(questions: list[dict], search) -> list[int | None]:
    ranks = []
    for q in questions:
        got = [(c.repo, c.path) for c in search(q["question"])]
        ranks.append(first_hit_rank(got, [(e["repo"], e["path"]) for e in q["expected"]]))
    return ranks


def stats_by_needs(questions: list[dict], ranks: list[int | None]) -> dict:
    out = {"overall": group_stats(ranks)}
    for need in NEEDS:
        picked = [r for q, r in zip(questions, ranks) if q["needs"] == need]
        if picked:
            out[need] = group_stats(picked)
    return out


def provenance_violations(questions: list[dict]) -> dict:
    names = retriever.repo_names()
    bad = []
    for q in questions:
        named = repos_named_in(q["question"], names)
        if any(c.origin == "third_party" and c.repo not in named for c in search_for_answer(q["question"])):
            bad.append(q["id"])
    return {"questions": len(questions), "violations": len(bad), "ids": bad}


def run(run_date: str | None = None) -> dict:
    questions = load_golden()
    answerable = [q for q in questions if q["needs"] != "refuse"]
    first = ranks_of(answerable, search_for_answer)
    again = ranks_of(answerable, search_for_answer)
    split = {}
    for name in ("tune", "holdout"):
        picked = [(q, r) for q, r in zip(answerable, first) if q["split"] == name]
        split[name] = stats_by_needs([q for q, _ in picked], [r for _, r in picked])

    def best(q):
        top = retrieve(q["question"], top_k=1, strategy="dense")
        return top[0].score if top else 0.0

    refuse = [q for q in questions if q["needs"] == "refuse"]
    reads = code_read.run()
    return {
        "git_sha": git_sha().removesuffix("-dirty"),
        "git_dirty": git_sha().endswith("-dirty"),
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "date": run_date or date.today().isoformat(),
        "collection": settings.collection,
        "points": vector_store.count(),
        "k": settings.top_k,
        "strategy": "hybrid, one lane",
        "holdout_n": split["holdout"]["overall"]["n"],
        "holdout_hit_rate": split["holdout"]["overall"]["hit_rate"],
        "holdout_mrr": split["holdout"]["overall"]["mrr"],
        "code_read_n": reads["end_to_end"]["n"],
        "code_read_hit_rate": reads["end_to_end"]["hit_rate"],
        "repeat_identical": first == again,
        "split": split,
        "provenance": provenance_violations(questions),
        "refusal_table": refusal_table([best(q) for q in answerable], [best(q) for q in refuse]),
        "code_read": reads,
        "misses": [
            {"id": q["id"], "needs": q["needs"], "split": q["split"], "question": q["question"]}
            for q, r in zip(answerable, first)
            if r is None
        ],
    }


def cell(stats: dict) -> str:
    low, high = stats["ci"]
    mrr = f", MRR {stats['mrr']:.2f}" if "mrr" in stats else ""
    return f"{stats['hit_rate']:.2f} ({low:.2f} to {high:.2f}){mrr}, n={stats['n']}"


def to_markdown(r: dict) -> str:
    lines = [
        f"I ran this on {r['date']} against the collection {r['collection']} ({r['points']} points), code {r['git_sha']}{' with uncommitted changes' if r['git_dirty'] else ''}.",
        f"The search returns the top {r['k']} chunks for each question. Hit rate is the share of questions where "
        "an expected file is in what comes back, and the bracket is a Wilson 95% interval. "
        "I only changed settings by looking at the tune questions; holdout is for checking afterwards.",
        "I ran the whole set twice in a row and the rankings were "
        + ("identical." if r["repeat_identical"] else "not identical."),
    ]
    for name in ("tune", "holdout"):
        lines += ["", f"### {name}", "", "| questions need | result |", "|---|---|"]
        lines += [f"| {group} | {cell(stats)} |" for group, stats in r["split"][name].items()]
    p = r["provenance"]
    lines += [
        "",
        f"Provenance: {p['violations']} of {p['questions']} questions came back with a third-party item "
        "while its repo was not named in the question.",
    ]
    reads = r["code_read"]
    lines += [
        "",
        "### reading code",
        "",
        "| check | result |",
        "|---|---|",
        f"| read the right file card, window holds the fact | {cell(reads['direct'])} |",
        f"| search, then read, window holds the fact | {cell(reads['end_to_end'])} |",
        "",
        f"This check has only {reads['direct']['n']} questions, so its interval is wide.",
    ]
    if r["refusal_table"]:
        lines += ["", "| score below | unanswerable refused | answerable falsely refused |", "|---|---|---|"]
        for t in r["refusal_table"]:
            lines.append(
                f"| {t['threshold']:.2f} | {t['refused_unanswerable']}/{t['unanswerable']} "
                f"| {t['false_refusals']}/{t['answerable']} |"
            )
    lines += ["", "What I tried is in [experiments.md](../experiments.md)."]
    return "\n".join(lines) + "\n"


def gate_failures(result: dict) -> list[str]:
    scores = {"hit_rate": result["holdout_hit_rate"], "mrr": result["holdout_mrr"]}
    return check_gate(scores, load_thresholds()["retrieval"])


def write_latest(result: dict) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "latest.json").write_text(json.dumps(result, indent=2) + "\n")
    (RESULTS_DIR / "latest.md").write_text(to_markdown(result))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-gate", action="store_true")
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--date")
    args = parser.parse_args()
    if refuse_dirty(args.allow_dirty):
        return 2
    result = run(args.date)
    print(to_markdown(result))
    failed = [] if args.no_gate else gate_failures(result)
    for msg in failed:
        print("REGRESSION:", msg)
    if failed:
        return 1
    write_latest(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
