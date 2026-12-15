"""Measure time to first word against a running server, once cold and once repeated."""

import argparse
import json
import statistics
import time
from datetime import date

import httpx

from eval.metrics import EVAL_DIR, RESULTS_DIR
from eval.retrieval import git_sha


def parse_sse(lines):
    event = None
    for line in lines:
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            try:
                data = json.loads(line[5:].strip())
            except ValueError:
                data = {}
            yield event, data


def ask(client: httpx.Client, url: str, question: str, pass_name: str) -> dict:
    row = {"question": question, "pass": pass_name, "ttft_s": None, "total_s": None, "error": None}
    start = time.monotonic()
    try:
        with client.stream("POST", f"{url}/v1/chat/stream", json={"message": question}) as resp:
            if resp.status_code != 200:
                row["error"] = {"code": f"http_{resp.status_code}", "retry_after": None}
            else:
                read_events(resp.iter_lines(), row, start)
    except httpx.HTTPError as e:
        row["error"] = {"code": type(e).__name__, "retry_after": None}
    row["total_s"] = round(time.monotonic() - start, 3)
    return row


def read_events(lines, row: dict, start: float) -> None:
    for event, data in parse_sse(lines):
        if event == "token" and row["ttft_s"] is None:
            row["ttft_s"] = round(time.monotonic() - start, 3)
        elif event == "error":
            row["error"] = {"code": data.get("code"), "retry_after": data.get("retry_after")}


def summarize(rows: list[dict]) -> dict:
    out = {}
    for name in ("new", "repeat"):
        mine = [r for r in rows if r["pass"] == name]
        times = [r["ttft_s"] for r in mine if r["error"] is None and r["ttft_s"] is not None]
        out[name] = {
            "median_ttft_s": round(statistics.median(times), 3) if times else None,
            "max_ttft_s": max(times) if times else None,
            "answered": len(times),
            "errored": len(mine) - len(times),
        }
    return out


def run(client: httpx.Client, url: str, questions: list[str], pause: float, sleep=time.sleep) -> list[dict]:
    rows = []
    for name in ("new", "repeat"):
        for q in questions:
            if rows:
                sleep(pause)
            row = ask(client, url, q, name)
            rows.append(row)
            shown = row["error"] or f"ttft {row['ttft_s']}s"
            print(f"{name:6} {shown}  total {row['total_s']}s  {q}")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--questions", default=str(EVAL_DIR / "latency_questions.txt"))
    parser.add_argument("--pause", type=float, default=13)
    parser.add_argument("--top-k", type=int, required=True, help="the RETRIEVAL_TOP_K the server was started with")
    args = parser.parse_args()
    if args.pause < 0:
        parser.error("--pause must not be negative")
    url = args.url.rstrip("/")
    with open(args.questions) as f:
        questions = [line.strip() for line in f if line.strip()]
    with httpx.Client(timeout=httpx.Timeout(120, connect=5)) as client:
        rows = run(client, url, questions, args.pause)
    summary = summarize(rows)
    result = {
        "date": date.today().isoformat(),
        "label": args.label,
        "url": url,
        "git_sha": git_sha(),
        "top_k": args.top_k,
        "requests": rows,
        "summary": summary,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"latency-{args.label}.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
