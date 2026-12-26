"""Where the time of an answer goes, measured against a running server.

    python scripts/speed_check.py --url https://diablo-raghav.duckdns.org --label before

Asks four questions, three times each: 12 chat messages in about 80 seconds, under the limit of 10 a minute. They
use the real model, so they count against its daily budget. Compare two versions with the same command, each run
soon after its deploy. The first run is shown apart, because later ones may find files that the first one cached."""

import argparse
import json
import statistics
import time
from datetime import datetime, timezone

import httpx

QUESTIONS = (
    "Where does he study and what is his degree?",
    "How does his HTTP server handle many connections at once?",
    "How does the circuit breaker in his llm-gateway decide to open?",
    "How does Diablo merge the results of its two searches?",
)
# "visible" is measured here: from sending the question to the first text a visitor can read. The rest comes from
# the server; versions that do not time a part leave it out.
FIELDS = ("visible", "retrieve", "search", "read_code", "model_wait", "thinking", "first_token", "total")
GAP_S = 6.5


def ask(client: httpx.Client, url: str, question: str) -> dict:
    began = time.perf_counter()
    visible = event = None
    with client.stream("POST", f"{url}/v1/chat/stream", json={"message": question}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: ") and event == "token" and visible is None:
                visible = round((time.perf_counter() - began) * 1000)
            elif line.startswith("data: ") and event == "error":
                return {"error": json.loads(line[6:]).get("code")}
            elif line.startswith("data: ") and event == "done":
                timed = json.loads(line[6:])["latency_ms"]
                return {"visible": visible, **{k: v for k, v in timed.items() if v is not None}}
    return {"error": "no done event"}


def spread(values: list[int]) -> str:
    return f"{round(statistics.median(values))} ({min(values)}-{max(values)})" if values else "-"


def table(rows: list[dict]) -> str:
    """Milliseconds as "median (lowest-highest)", for the first run of each question and for the later ones."""
    lines = [f"{'ms':<12} {'first run':>24} {'later runs':>24}"]
    for name in FIELDS:
        first = [r[name] for r in rows if r["run"] == 1 and name in r]
        later = [r[name] for r in rows if r["run"] > 1 and name in r]
        if first or later:
            lines.append(f"{name:<12} {spread(first):>24} {spread(later):>24}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--label", required=True, help="printed and saved with the numbers, for example before")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", help="also write every single measurement to this JSON file")
    args = parser.parse_args()
    url = args.url.rstrip("/")
    rows = []
    with httpx.Client(timeout=60) as client:
        version = client.get(f"{url}/v1/status").json()["version"]
        for run in range(1, args.runs + 1):
            for question in QUESTIONS:
                began = time.monotonic()
                rows.append({"question": question, "run": run, **ask(client, url, question)})
                print(rows[-1])
                last = run == args.runs and question == QUESTIONS[-1]
                time.sleep(0 if last else max(0, GAP_S - (time.monotonic() - began)))
    failed = sum("error" in r for r in rows)
    print(f"\n{args.label}, version {version}, {len(rows)} answers, {failed} failed\n{table(rows)}")
    if args.out:
        measured = {"label": args.label, "url": url, "version": version, "at": datetime.now(timezone.utc).isoformat()}
        with open(args.out, "w") as f:
            json.dump({**measured, "rows": rows}, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
