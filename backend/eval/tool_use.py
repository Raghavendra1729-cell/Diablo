"""Does the deployed Diablo call the right live tool, and does the answer carry the live numbers?

python -m eval.tool_use --base-url https://... [--pace 8]

Each question goes to /v1/chat/stream. The tools it really ran come from /v1/trace/{request_id}. The live numbers
to look for come from /v1/live, fetched once at the start. Results go to eval/results/tool_use.json."""

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone

import httpx
import yaml

from eval.latency import parse_sse
from eval.metrics import EVAL_DIR, RESULTS_DIR
from eval.retrieval import git_sha, refuse_dirty
from src.utils.guardrails import is_refusal

# A model's own polite decline, as opposed to the canned sentences that is_refusal knows.
DECLINE = re.compile(
    r"\b(?:i can only|i only (?:answer|talk|help)|not something i|can(?:'|no)t help|outside what)\b", re.I
)

LIVE_TOOLS = ("get_cp_profiles", "list_my_repos", "get_repo_activity")
TRACE_TRIES = 8
RETRY_CAP_S = 30


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text).lower())


def _site(live: dict, name: str) -> dict:
    return next((p for p in live.get("cp", []) if p.get("site") == name and p.get("ok")), {})


def _first_problem(site: dict) -> str | None:
    recent = site.get("recent") or []
    if not recent:
        return None
    problem = recent[0]["problem"]
    # Codeforces names start with the contest and index ("2297C MEX and XOR"); an answer may leave them out.
    return problem.split(" ", 1)[1] if site.get("site") == "codeforces" and " " in problem else problem


def live_facts(live: dict) -> dict[str, str | None]:
    """The values an answer should contain, as text. None when that site could not be read."""

    def text(value):
        return None if value is None else str(value)

    latest = (live.get("github") or {}).get("latest_push") or {}
    return {
        "cf_rating": text(_site(live, "codeforces").get("rating")),
        "lc_solved": text(_site(live, "leetcode").get("solved")),
        "lc_rating": text(_site(live, "leetcode").get("rating")),
        "atcoder_rating": text(_site(live, "atcoder").get("rating")),
        "codechef_rating": text(_site(live, "codechef").get("rating")),
        "latest_repo": latest.get("repo"),
        "recent_cf_problem": _first_problem(_site(live, "codeforces")),
        "recent_lc_problem": _first_problem(_site(live, "leetcode")),
    }


def percentile(values: list[float], p: float) -> int | None:
    """Nearest rank."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, -(-len(ordered) * p // 100) - 1)])


def score(rows: list[dict]) -> dict:
    right = [r for r in rows if r["tool_correct"]]
    facts = [r for r in rows if r["fact_checked"]]
    times = [r["total_ms"] for r in rows if r["error"] is None]
    off = [r for r in rows if r["off_topic"] and r["error"] is None]
    return {
        "n": len(rows),
        "tool_selection_accuracy": round(len(right) / len(rows), 3) if rows else None,
        "live_fact_rate": round(sum(r["fact_found"] for r in facts) / len(facts), 3) if facts else None,
        "live_fact_n": len(facts),
        "latency_p50_ms": percentile(times, 50),
        "latency_p95_ms": percentile(times, 95),
        "off_topic_refusal_rate": round(sum(r["refused"] for r in off) / len(off), 3) if off else None,
        "off_topic_n": len(off),
    }


def ask(client: httpx.Client, base: str, question: str) -> dict:
    """One chat turn: the answer, the request id and the client-side total time."""
    out = {"request_id": None, "answer": "", "error": None}
    start = time.monotonic()
    try:
        with client.stream("POST", f"{base}/v1/chat/stream", json={"message": question}) as resp:
            if resp.status_code != 200:
                out["error"] = f"http_{resp.status_code}"
            else:
                for event, data in parse_sse(resp.iter_lines()):
                    if event == "meta":
                        out["request_id"] = data.get("request_id")
                    elif event == "done":
                        out["answer"] = data.get("response", "")
                    elif event == "error":
                        out["error"] = data.get("code") or "error"
                        out["retry_after"] = data.get("retry_after")
    except httpx.HTTPError as e:
        out["error"] = type(e).__name__
    out["total_ms"] = round((time.monotonic() - start) * 1000)
    return out


def tools_run(client: httpx.Client, base: str, request_id: str | None, sleep=time.sleep) -> list[dict] | None:
    """The tools the server ran, from the trace (saved a moment after the answer). None if it never shows up."""
    for _ in range(TRACE_TRIES):
        if request_id:
            try:
                resp = client.get(f"{base}/v1/trace/{request_id}")
                if resp.status_code == 200:
                    return resp.json().get("tools") or []
            except httpx.HTTPError:
                pass
        sleep(1)
    return None


def run_case(client: httpx.Client, base: str, case: dict, facts: dict, sleep=time.sleep) -> dict:
    got = ask(client, base, case["question"])
    if got["error"] == "rate_limited" and (got.get("retry_after") or 0) <= RETRY_CAP_S:
        sleep((got.get("retry_after") or 1) + 1)
        got = ask(client, base, case["question"])
    tools = tools_run(client, base, got["request_id"], sleep) if got["error"] is None else None
    called = sorted({t["name"] for t in tools or [] if t["name"] in LIVE_TOOLS})
    expected = case["expected_tool"]
    wanted = [] if expected == "none" else [expected]
    value = facts.get(case.get("fact")) if case.get("fact") else None
    return {
        "question": case["question"],
        "expected_tool": expected,
        "tools_called": called if tools is not None else None,
        "tool_correct": tools is not None and called == wanted,
        "fact": case.get("fact"),
        "fact_value": value,
        "fact_checked": value is not None and got["error"] is None,
        "fact_found": value is not None and _plain(value) in _plain(got["answer"]),
        "off_topic": bool(case.get("off_topic")),
        "refused": is_refusal(got["answer"]) or DECLINE.search(got["answer"]) is not None,
        "total_ms": got["total_ms"],
        "error": got["error"] or (None if tools is not None else "trace_missing"),
        "answer": got["answer"],
    }


def run(client: httpx.Client, base: str, cases: list[dict], pace: float, sleep=time.sleep) -> tuple[list[dict], dict]:
    live = client.get(f"{base}/v1/live").json()
    facts = live_facts(live)
    print("live facts:", json.dumps(facts))
    rows = []
    for i, case in enumerate(cases):
        if i:
            sleep(pace)
        row = run_case(client, base, case, facts, sleep)
        rows.append(row)
        mark = "ok  " if row["tool_correct"] else "MISS"
        print(f"{mark} {row['tools_called']} (want {row['expected_tool']}) {row['total_ms']}ms  {row['question']}")
    return rows, facts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument(
        "--pace", type=float, default=8, help="seconds between questions (the gateway key allows 10 a minute)"
    )
    parser.add_argument("--cases", default=str(EVAL_DIR / "tool_use_cases.yaml"))
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()
    if args.pace < 0:
        parser.error("--pace must not be negative")
    if refuse_dirty(args.allow_dirty):
        return 1
    base = args.base_url.rstrip("/")
    cases = yaml.safe_load(open(args.cases))
    with httpx.Client(timeout=httpx.Timeout(120, connect=10)) as client:
        rows, _ = run(client, base, cases, args.pace)
    result = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "base_url": base,
        **score(rows),
        "cases": rows,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / "tool_use.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "cases"}, indent=2))
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
