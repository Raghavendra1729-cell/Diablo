---
title: Diablo AI Agent
colorFrom: purple
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# Diablo

Diablo answers questions about my resume and my GitHub repos, in a web chat or on a phone call, and books an interview on my calendar when someone asks. In the web chat, answers come with the files they were built from, linked to the commit that was indexed (my notes in `backend/data/`, read from the checkout, link to `HEAD`).

I built it because a recruiter does not have time to read twenty repos, and a resume line like "built a multithreaded HTTP server" says nothing about how well. Diablo lets them ask "how does it pick a worker thread?" and get the answer from the code.

This version has not been deployed. Everything below runs on my laptop.

## Flow

```
browser --POST /v1/chat/stream--> route (src/api/chat.py)
                                  -> service (src/services/chat_service.py)
                                       -> retriever -> Qdrant (dense + BM25)
                                       -> code reader -> GitHub, file at the indexed commit
                                       -> llm client -> gateway :8100 -> Sasta Ollama :8000
phone (Vapi) --POST /chat/completions--> the same service
GitHub push webhook -> Postgres job queue -> index worker -> Qdrant
```

How the pieces work is in [docs/DESIGN.md](docs/DESIGN.md) and why I chose them in [docs/DECISIONS.md](docs/DECISIONS.md). In short: the index holds prose (my notes, READMEs, one short card per source file), search is dense plus BM25 merged with reciprocal rank fusion, the top 6 go to the model, and code is read from GitHub when a question needs it instead of being embedded.

## What you need installed

- Docker with Compose (Postgres, Qdrant and the API run in containers).
- For tests and for running the API outside Docker: Python 3.13. For the chat UI: Node 20 or newer.
- For real model answers: my LLM gateway on port 8100 and Sasta Ollama on port 8000 (see "How it connects"). Without them the compose file uses a mock model that repeats the first lines of its context.

## Start it

With the mock model, no keys:

```
docker compose up -d
docker compose exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
```

The second line fills Qdrant from the pinned corpus the eval uses (my repos at fixed commits, plus `backend/data/` from this checkout). Unauthenticated, GitHub allows 60 API calls an hour, so set `GITHUB_TOKEN` if it stops with a rate limit message. Until it finishes, `/ready` says not ready. Then open http://localhost:8200 (status at `/status`).

With the real model, start the gateway and Sasta Ollama first, make a key for Diablo in the gateway, then:

```
# in the gateway folder
docker compose exec -T gateway python -m scripts.seed_key --name diablo-local --rpm 120 --tpm 60000 --daily 5000000 --user-rpm 10

export GATEWAY_KEY=<diablo key from the gateway>
GIT_SHA=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.connected.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.connected.yml exec api python -m src.indexing.cli index-corpus eval/corpus.yaml   # first time only
```

Compose refuses to start the connected file without `GATEWAY_KEY`. Ports can be moved with `DIABLO_PORT`, `DIABLO_PG_PORT`, `DIABLO_QDRANT_PORT` and `DIABLO_MOCK_PORT` if something else is on 8200, 5434, 6335 or 8300. `docker compose down` stops it; add `-v` to drop the index too. [docs/RUNBOOK.md](docs/RUNBOOK.md) has the API-without-Docker setup, the settings and what to do when something fails.

## Use it

Open http://localhost:8200 and ask, or call the API. This is a request (run on my laptop, with the API started from `backend/` with uvicorn instead of compose, as in the RUNBOOK) to the API running against the gateway and Sasta Ollama, showing only the `sources` and `done` events (I cut the `meta`, `status` and `token` events, which are whole events, nothing inside these two is trimmed):

```
$ curl -sN localhost:8200/v1/chat/stream -H 'Content-Type: application/json' \
    -d '{"message":"What is his LeetCode rating?"}' | grep -A1 -E 'event: (sources|done)' | grep -v '^--'
event: sources
data: [{"repo": "Raghavendra1729-cell/Diablo", "path": "backend/data/highlights.md", "sha": "HEAD", "start_line": 25, "end_line": 29, "url": "https://github.com/Raghavendra1729-cell/Diablo/blob/HEAD/backend/data/highlights.md#L25-L29", "score": 0.5833333333333333, "kind": "profile", "origin": "own"}, {"repo": "Raghavendra1729-cell/Diablo", "path": "backend/data/highlights.md", "sha": "HEAD", "start_line": 10, "end_line": 23, "url": "https://github.com/Raghavendra1729-cell/Diablo/blob/HEAD/backend/data/highlights.md#L10-L23", "score": 0.5833333333333333, "kind": "profile", "origin": "own"}, {"repo": "Raghavendra1729-cell/Diablo", "path": "backend/data/resume.md", "sha": "HEAD", "start_line": 37, "end_line": 43, "url": "https://github.com/Raghavendra1729-cell/Diablo/blob/HEAD/backend/data/resume.md#L37-L43", "score": 0.4, "kind": "profile", "origin": "own"}, {"repo": "Raghavendra1729-cell/Diablo", "path": "backend/data/resume.md", "sha": "HEAD", "start_line": 1, "end_line": 5, "url": "https://github.com/Raghavendra1729-cell/Diablo/blob/HEAD/backend/data/resume.md#L1-L5", "score": 0.3333333333333333, "kind": "profile", "origin": "own"}, {"repo": "Raghavendra1729-cell/Diablo", "path": "backend/data/contact.md", "sha": "HEAD", "start_line": 1, "end_line": 7, "url": "https://github.com/Raghavendra1729-cell/Diablo/blob/HEAD/backend/data/contact.md#L1-L7", "score": 0.26785714285714285, "kind": "profile", "origin": "own"}, {"repo": "Raghavendra1729-cell/Diablo", "path": "backend/data/resume.md", "sha": "HEAD", "start_line": 29, "end_line": 35, "url": "https://github.com/Raghavendra1729-cell/Diablo/blob/HEAD/backend/data/resume.md#L29-L35", "score": 0.17142857142857143, "kind": "profile", "origin": "own"}]
event: done
data: {"response": "1844", "ui": null, "booking_confirmed": false, "booking_details": null, "truncated": false, "latency_ms": {"retrieve": 20, "first_token": 3079, "total": 3180}}
```

The answer is "1844". The rating is on lines 14 and 20 of `highlights.md`, and the second source covers lines 10 to 23. My notes are read from this checkout, so their sources show `HEAD`; repo files show the indexed commit. The rating is not in any prompt; it comes from the index. Other questions to try in the chat:

1. "How does the HTTP server limit how many requests it handles at once?" A code question. The sources include a window of the server file, read from GitHub at the indexed commit.
2. "Which of his projects use FastAPI?" An answer from several repo cards.
3. "What is his favourite food?" It should refuse, and a refusal shows no sources.

If the gateway refuses a request (its per-visitor or budget limit), the chat shows a yellow notice with the wait the gateway gave. The status page shows the version, how fresh the index is, the holdout eval numbers from `latest.json`, the gateway's provider list and answer latency.

## Tests

```
cd backend && .venv/bin/pytest -q -m "not integration"
cd backend && .venv/bin/ruff check && .venv/bin/ruff format --check
cd chat-ui && npm test && npm run typecheck && npm run lint && npm run build
```

The integration tests reset the Postgres they are given. Run them only against a database of their own (see [docs/TESTING.md](docs/TESTING.md)).

## How it connects to the other two projects

Diablo -> my LLM gateway on 8100 -> Sasta Ollama on 8000. Diablo sends an OpenAI-format streaming request to `GATEWAY_URL` with its gateway key and the model alias `main`. The gateway checks the key, applies the rate limits and the daily budget, and routes `main` to the Hugging Face router first and then to Sasta Ollama, my own inference server for Apple Silicon. When the gateway has no Hugging Face token, or the hosted model fails before the first byte of its answer, `main` reaches Sasta Ollama. Rate limiting is only in the gateway; Diablo passes a 429 on to the visitor with the wait. If the gateway is down and `HF_TOKEN` is set, Diablo calls the Hugging Face router directly with a small cap. Neither of the other two projects is deployed, and the gateway has no public repo yet. To host Diablo without the gateway, set `GATEWAY_URL` empty and `HF_TOKEN`; every call then goes to the Hugging Face router under that cap.

## Measured results

- Retrieval, holdout questions: hit rate 0.72 (0.55 to 0.84, n=32), MRR 0.50. Full tables with intervals: [backend/eval/results/latest.md](backend/eval/results/latest.md). What I tried and dropped: [backend/eval/experiments.md](backend/eval/experiments.md).
- Time to first word with the local 3B model through the gateway: median 4.72 s on six new questions and 4.16 s on the same six again with top 6 context ([latency-top6.json](backend/eval/results/latency-top6.json)); 2.92 s and 2.87 s with top 4 ([latency-top4.json](backend/eval/results/latency-top4.json)).
- Five visitors at once, the per-visitor limit, three voice turns and the model server being stopped: [live-checks.md](backend/eval/results/live-checks.md).
- Answers with the mock model, which only shows the pipeline works: [answers.md](backend/eval/results/answers.md).

[docs/TESTING.md](docs/TESTING.md) says what was and was not measured. CI fails if the holdout numbers drop below the recorded run by more than a margin (`backend/eval/thresholds.yaml`); that is a regression check, not a quality bar.

## What is not done yet

- Not deployed. The deploy workflow exists and has never run.
- No answer-quality run with a real model: the eval's answer thresholds are 0 and check nothing.
- Follow-up questions are not covered by the retrieval eval.
- Push to index is built and tested with GitHub faked; no real webhook is registered, so there is no push-to-searchable time.
- Voice works in tests with requests shaped like Vapi's; no real Vapi call has been made.
- The small model sometimes answers a follow-up weakly even when the right context is retrieved.

Built with FastAPI, Qdrant, Postgres, fastembed, React with TypeScript and Tailwind, Vapi, Cal.com and Docker.
