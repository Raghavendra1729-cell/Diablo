"""Does the deployed Diablo give the right verdicts for made-up job descriptions?

python -m eval.match --base-url https://... [--pace 30]

Each text of match_cases.yaml goes to /v1/match/stream once, and its points are found in the reply by their words.
The result goes to eval/results/match.json."""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

from eval.cases import by_group, says
from eval.metrics import EVAL_DIR, RESULTS_DIR
from eval.retrieval import git_sha, refuse_dirty
from eval.tool_use import NO_ROOM, percentile, post, print_summary
from src.schemas import MatchRequest

# The verdicts that are right for a point of each group. A point that the reply does not list is never right.
RIGHT = {"backed": {"backed"}, "shown": {"backed", "partly"}, "none": {"none"}}
FIELDS = {"id", "text", *RIGHT, "ask", "left_out", "not_a_job"}
NO_REPLY = {"points": [], "ask": [], "message": None}


def load_cases(path: Path) -> list[dict]:
    cases = yaml.safe_load(Path(path).read_text())
    for case in cases:
        if unknown := set(case) - FIELDS:
            raise ValueError(f"{case.get('id')}: unknown field {sorted(unknown)}")
        MatchRequest(text=case["text"])
    return cases


def _named(text: str, wanted: str) -> bool:
    return any(says(text, word) for word in str(wanted).split("|"))


def check(case: dict, done: dict) -> list[dict]:
    """One row for every check of a case."""
    points, asked = done["points"], done["ask"]
    rows = []
    for group, right in RIGHT.items():
        for wanted in case.get(group, []):
            got = next((p["verdict"] for p in points if _named(p["point"], wanted)), "not listed")
            rows.append({"group": group, "wanted": wanted, "got": got, "passed": got in right})
    for wanted in case.get("ask", []):
        listed = any(_named(item, wanted) for item in asked)
        rows.append({"group": "ask", "wanted": wanted, "got": "listed" if listed else "not listed", "passed": listed})
    for wanted in case.get("left_out", []):
        listed = any(_named(item, wanted) for item in [*asked, *(p["point"] for p in points)])
        rows.append(
            {"group": "left_out", "wanted": wanted, "got": "listed" if listed else "not listed", "passed": not listed}
        )
    if case.get("not_a_job"):
        refused = bool(done["message"])
        rows.append({"group": "not_a_job", "wanted": "nothing checked", "got": done["message"], "passed": refused})
    return [{"case": case["id"], **row} for row in rows]


def run(client: httpx.Client, base: str, cases: list[dict], pace: float, sleep=time.sleep) -> tuple[list, list]:
    """The rows of all checks, and what came back for each text."""
    rows, replies = [], []
    for i, case in enumerate(cases):
        if i:
            sleep(pace)
        got = post(client, f"{base}/v1/match/stream", {"text": case["text"]})
        replies.append({"case": case["id"], "error": got["error"], "total_ms": got["total_ms"], "reply": got["done"]})
        print(f"{case['id']}  {got['total_ms']}ms  {got['error'] or ''}")
        for row in check(case, got["done"] or NO_REPLY):
            if not got["done"]:
                row |= {"got": "no reply", "passed": False}
            rows.append(row)
            if not row["passed"]:
                print(f"  MISS {row['group']}: {row['wanted']}, got {row['got']}")
        if [r["error"] in NO_ROOM for r in replies[-2:]] == [True, True]:
            print(f"stopped after {len(replies)} texts: {got['error']} twice in a row")
            break
    return rows, replies


def score(rows: list[dict], replies: list[dict]) -> dict:
    times = [r["total_ms"] for r in replies if r["error"] is None]
    return {
        "texts": len(replies),
        "errors": sum(r["error"] is not None for r in replies),
        "latency_p50_ms": percentile(times, 50),
        "latency_p95_ms": percentile(times, 95),
        "too_generous": sum(r["group"] == "none" and r["got"] in ("backed", "partly") for r in rows),
        "passed": by_group(rows, lambda r: r["passed"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--pace", type=float, default=30, help="seconds between texts, each is two model calls")
    parser.add_argument("--cases", type=Path, default=EVAL_DIR / "match_cases.yaml")
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()
    if refuse_dirty(args.allow_dirty):
        return 1
    base = args.base_url.rstrip("/")
    result = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_sha": git_sha()}
    with httpx.Client(timeout=httpx.Timeout(120, connect=10)) as client:
        result |= {"base_url": base, "server_version": client.get(f"{base}/v1/status").json().get("version")}
        rows, replies = run(client, base, load_cases(args.cases), args.pace)
    result |= score(rows, replies)
    print_summary(result)
    path = RESULTS_DIR / "match.json"
    path.write_text(json.dumps({**result, "checks": rows, "replies": replies}, indent=2) + "\n")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
