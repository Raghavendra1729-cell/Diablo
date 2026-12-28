"""Does the deployed Diablo call the right live tool, and is the answer what the case asks for?

python -m eval.tool_use --base-url https://... [--cases eval/cases_tune.yaml] [--pace 8]
python -m eval.tool_use --server-only --cases eval/cases_tune.yaml

Each question goes to /v1/chat/stream. The tools it really ran come from /v1/trace/{request_id}. The live numbers
to look for come from /v1/live, fetched once at the start. Results go to eval/results/, one file per case file.
--server-only asks nobody: it shows what the word patterns decide before a model is called."""

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from eval.cases import DECLINE, by_group, check_answer, load_cases, server_only
from eval.latency import parse_sse
from eval.metrics import EVAL_DIR, RESULTS_DIR
from eval.retrieval import git_sha, refuse_dirty
from src.tools.tool_executor import LIVE_TOOLS
from src.utils.guardrails import is_refusal

TRACE_TRIES = 8
RETRY_CAP_S = 30
# The site is for visitors first: a run stops when it is told twice in a row that there is no room.
NO_ROOM = ("rate_limited", "model_busy", "http_429")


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

    github = live.get("github") or {}
    latest = github.get("latest_push") or {}
    return {
        "cf_rank": text(_site(live, "codeforces").get("rank")),
        "cf_max": text(_site(live, "codeforces").get("max_rating")),
        "codechef_max": text(_site(live, "codechef").get("max_rating")),
        "atcoder_solved": text(_site(live, "atcoder").get("solved")),
        "public_repos": text(github.get("public_repos")),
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
    answered = [r for r in rows if r["error"] is None]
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
        "passed": by_group(answered, lambda r: r["passed"]),
        "tool": by_group(answered, lambda r: r["tool_correct"]),
        "errors": len(rows) - len(answered),
    }


def post(client: httpx.Client, url: str, body: dict) -> dict:
    """One request to a route that streams: the request id, what `done` carried, the error code, the total time."""
    out = {"request_id": None, "done": None, "error": None}
    start = time.monotonic()
    try:
        with client.stream("POST", url, json=body) as resp:
            if resp.status_code != 200:
                out["error"] = f"http_{resp.status_code}"
            else:
                for event, data in parse_sse(resp.iter_lines()):
                    if event == "meta":
                        out["request_id"] = data.get("request_id")
                    elif event == "done":
                        out["done"] = data
                    elif event == "error":
                        out["error"] = data.get("code") or "error"
                        out["retry_after"] = data.get("retry_after")
    except httpx.HTTPError as e:
        out["error"] = type(e).__name__
    out["total_ms"] = round((time.monotonic() - start) * 1000)
    return out


def ask(client: httpx.Client, base: str, question: str, history: list[dict] | None = None) -> dict:
    """One chat turn, with the answer."""
    body = {"message": question, **({"history": history} if history else {})}
    got = post(client, f"{base}/v1/chat/stream", body)
    return {**got, "answer": (got["done"] or {}).get("response", "")}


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
    got = ask(client, base, case["question"], case.get("history"))
    if got["error"] == "rate_limited" and (got.get("retry_after") or 0) <= RETRY_CAP_S:
        sleep((got.get("retry_after") or 1) + 1)
        got = ask(client, base, case["question"], case.get("history"))
    tools = tools_run(client, base, got["request_id"], sleep) if got["error"] is None else None
    called = sorted({t["name"] for t in tools or [] if t["name"] in LIVE_TOOLS})
    expected = case["expected_tool"]
    tool_correct = tools is not None and (expected == "any" or called == [t for t in [expected] if t != "none"])
    value = facts.get(case.get("fact")) if case.get("fact") else None
    fact_found = value is not None and _plain(value) in _plain(got["answer"])
    checks = check_answer(case, got["answer"])
    if value is not None:
        checks["fact"] = fact_found
    return {
        "id": case.get("id"),
        "group": case["group"],
        "question": case["question"],
        "expected_tool": expected,
        "tools_called": called if tools is not None else None,
        "tool_correct": tool_correct,
        "checks": checks,
        "passed": got["error"] is None and tool_correct and all(checks.values()),
        "fact": case.get("fact"),
        "fact_value": value,
        "fact_checked": value is not None and got["error"] is None,
        "fact_found": fact_found,
        "off_topic": bool(case.get("off_topic")),
        "refused": is_refusal(got["answer"]) or DECLINE.search(got["answer"]) is not None,
        "total_ms": got["total_ms"],
        "error": got["error"] or (None if tools is not None else "trace_missing"),
        "answer": got["answer"],
    }


def run(
    client: httpx.Client, base: str, cases: list[dict], pace: float, sleep=time.sleep, quiet: bool = False
) -> tuple[list[dict], dict]:
    live = client.get(f"{base}/v1/live").json()
    facts = live_facts(live)
    print("live facts:", json.dumps(facts))
    rows = []
    for i, case in enumerate(cases):
        if i:
            sleep(pace)
        row = run_case(client, base, case, facts, sleep)
        rows.append(row)
        failed = [name for name, ok in row["checks"].items() if not ok]
        mark = "ok  " if row["passed"] else "MISS"
        why = row["error"] or f"{row['tools_called']} (want {row['expected_tool']}) {' '.join(failed)}"
        # A holdout question that fails is not shown, so that nobody tunes on it by accident.
        print(f"{mark} {row['total_ms']}ms  " + (row["id"] if quiet else f"{why}  {row['question']}"))
        if [r["error"] in NO_ROOM for r in rows[-2:]] == [True, True]:
            print(f"stopped after {len(rows)} questions: {row['error']} twice in a row")
            break
    return rows, facts


def print_summary(result: dict) -> None:
    """One line per value, and one per group for the shares with their Wilson 95% intervals."""
    for key, value in result.items():
        if isinstance(value, dict):
            for group, s in value.items():
                print(f"{key:8} {group:12} {s['hits']:3} of {s['n']:3}  {s['share']}  {s['ci']}")
        elif key != "cases":
            print(f"{key}: {value}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url")
    parser.add_argument("--server-only", action="store_true", help="no network: what the word patterns decide")
    parser.add_argument(
        "--pace", type=float, default=8, help="seconds between questions (the gateway key allows 10 a minute)"
    )
    parser.add_argument("--cases", type=Path, default=EVAL_DIR / "tool_use_cases.yaml")
    parser.add_argument("--only", help="ids to ask, separated by commas")
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()
    if args.pace < 0:
        parser.error("--pace must not be negative")
    if not args.server_only and not args.base_url:
        parser.error("give --base-url or --server-only")
    if refuse_dirty(args.allow_dirty):
        return 1
    cases = load_cases(args.cases)
    if args.only:
        cases = [c for c in cases if c.get("id") in args.only.split(",")]
    if not cases:
        print(f"no cases in {args.cases}")
        return 0
    result = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_sha": git_sha()}
    name = args.cases.stem.removesuffix("_cases")
    if args.server_only:
        name += "_server_only"
        result |= server_only(cases)
    else:
        base = args.base_url.rstrip("/")
        with httpx.Client(timeout=httpx.Timeout(120, connect=10)) as client:
            result |= {"base_url": base, "server_version": client.get(f"{base}/v1/status").json().get("version")}
            rows, _ = run(client, base, cases, args.pace, quiet="holdout" in name)
        result |= {**score(rows), "cases": rows}
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{name}.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print_summary(result)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
