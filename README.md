# Diablo

Diablo answers questions about my resume and my GitHub repos, in a web chat or on a phone call, and books an interview on my calendar when someone asks. In the web chat an answer lists the files it was built from, linked to the commit that was indexed.

![The LeetCode question answered, with the notes files it came from listed under it, and a question about pay marked Private below](docs/images/answer.png)

I built it because a recruiter does not have time to read twenty repos, and a resume line like "built a multithreaded HTTP server" says nothing about how well. It is live at https://diablo-raghav.duckdns.org, on one Oracle Cloud VM next to my gateway; [docs/DEPLOY.md](docs/DEPLOY.md) describes how it is deployed.

## Run it

You need Docker with Compose. Tests and running the API outside Docker need Python 3.13, and the chat UI needs Node 20 or newer.

**Connected, with real models.** Diablo is the third of three projects: it calls my LLM gateway on port 8100, which calls a hosted model or Sasta Ollama on port 8000.

1. Start Sasta Ollama and the gateway from their own folders.
2. Make a key for Diablo in the gateway folder:
   ```
   docker compose exec -T gateway python -m scripts.seed_key --name diablo-local --rpm 120 --tpm 60000 --daily 5000000 --user-rpm 10
   ```
3. Start Diablo with that key, and fill the index the first time:
   ```
   export GATEWAY_KEY=<diablo key from the gateway>
   GIT_SHA=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.connected.yml up -d --build
   docker compose -f docker-compose.yml -f docker-compose.connected.yml exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
   ```
4. Open http://localhost:8200 (status at `/status`).

Compose refuses to start the connected file without `GATEWAY_KEY`. The index step fills Qdrant from the pinned corpus the eval uses (my repos at fixed commits, plus `backend/data/` from this checkout); until it finishes, `/ready` says not ready. Unauthenticated, GitHub allows 60 API calls an hour, so set `GITHUB_TOKEN` if it stops with a rate limit message.

**Without the other two projects, no keys.** The plain compose file uses a mock model that repeats the first lines of its context, which shows the pipeline and nothing about answer quality:

```
docker compose up -d
docker compose exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
```

Ports can be moved with `DIABLO_PORT`, `DIABLO_PG_PORT`, `DIABLO_QDRANT_PORT` and `DIABLO_MOCK_PORT` if something else is on 8200, 5434, 6335 or 8300. `docker compose down` stops it; add `-v` to drop the index too. [docs/RUNBOOK.md](docs/RUNBOOK.md) has the API-without-Docker setup, the settings and what to do when something fails. [docs/DEPLOY.md](docs/DEPLOY.md) covers putting it on a VM and watching it; that uses `docker-compose.prod.yml`, not the files above. How a commit reaches the VM, how it rolls back and what that does not give me is in [docs/DEPLOY.md, Deployment strategy](docs/DEPLOY.md#6-deployment-strategy).

## What it looks like

These screenshots are from the running app on my laptop, connected to the gateway; the answers in them were written by the hosted model the gateway routes to, not the local 3B model the measured latency numbers are for. A time shown in a screenshot is one request, not a measurement; the measured numbers are under "Measured results". There is no automated browser test.

| | |
|---|---|
| ![Welcome screen](docs/images/welcome.png) | The welcome screen: four starting questions, and the repos in the index on the right. |
| ![A project answer](docs/images/project-answer.png) | The end of an answer about one project's caching, with its sources: my notes, the repo and a code window from `routes.py`. |
| ![A private question](docs/images/private-question.png) | A question about salary is not answered: it is marked Private, lists no sources and offers questions that are answered. |
| ![How this was answered](docs/images/how-answered.png) | "How this was answered" for an earlier answer to the same caching question: the time each step took and the passages the model was given (my notes, README chunks and two code windows). |
| ![Status page](docs/images/status.png) | The top of the status page: version, how fresh the index is and the holdout eval numbers. Answer latency and the gateway's providers are further down the page. |
| ![Phone width](docs/images/phone.png) | The same chat at phone width. |
| ![Dark mode](docs/images/dark.png) | Dark mode follows the system setting. Here a question my notes do not cover and an off-topic request each get their own label and next step. |

The project in the second screenshot is in my live index but not in the pinned eval corpus, so a fresh `index-corpus` run does not have it ([docs/DECISIONS.md](docs/DECISIONS.md), "The live index has repos the eval corpus does not").

Three questions to try: "What is his LeetCode rating?" (answered from my notes), "Which of his projects use FastAPI?" (answered from several repos), and "What is his favourite food?" (my notes do not cover it, so it says so and shows no sources). If the gateway refuses a request because of its per-visitor or budget limit, the chat shows a yellow notice with the wait the gateway gave. The request and event formats are in [docs/API.md](docs/API.md).

## Measured results

- Retrieval, holdout questions: hit rate 0.72 (0.55 to 0.84, n=32), MRR 0.50. Full tables with intervals: [backend/eval/results/latest.md](backend/eval/results/latest.md). What I tried and dropped: [backend/eval/experiments.md](backend/eval/experiments.md).
- Time to first word with the local 3B model through the gateway: median 4.72 s on six new questions and 4.16 s on the same six again with top 6 context ([latency-top6.json](backend/eval/results/latency-top6.json)); 2.92 s and 2.87 s with top 4 ([latency-top4.json](backend/eval/results/latency-top4.json)).
- Five visitors at once, the per-visitor limit, three voice turns and the model server being stopped: [live-checks.md](backend/eval/results/live-checks.md).
- Answers with the mock model, which only shows the pipeline works: [answers.md](backend/eval/results/answers.md).

[docs/TESTING.md](docs/TESTING.md) says what was and was not measured. CI fails if the holdout numbers drop below the recorded run by more than a margin (`backend/eval/thresholds.yaml`); that is a regression check, not a quality bar.

```
cd backend && .venv/bin/pytest -q -m "not integration"
cd backend && .venv/bin/ruff check && .venv/bin/ruff format --check
cd chat-ui && npm test && npm run typecheck && npm run lint && npm run build
```

The integration tests reset the Postgres they are given, so I run them only against a database of their own.

## How it connects to the gateway and Sasta Ollama

Diablo -> my LLM gateway on 8100 -> the Hugging Face router, then Sasta Ollama on 8000. Diablo sends an OpenAI-format streaming request to `GATEWAY_URL` with its gateway key and the model alias `main`. The gateway checks the key, applies the rate limits and the daily budget, and routes `main` to the Hugging Face router first and then to Sasta Ollama, my own inference server for Apple Silicon. When the gateway has no Hugging Face token, or the hosted model fails before the first byte of its answer, `main` reaches Sasta Ollama.

I put rate limiting only in the gateway, and Diablo passes a 429 on to the visitor with the wait. I did not add a per-visitor limiter inside Diablo because an in-process one is lost on every restart, and one in Postgres or Redis would be a second limiter doing the gateway's job. The only cap in Diablo is the one on direct Hugging Face calls, described below; it protects my token when the gateway is not in the path.

If the gateway is down and `HF_TOKEN` is set, Diablo calls the Hugging Face router directly with a small cap. It does not fall back on a 429, because that is the gateway doing its job, or after the first token, because the visitor already sees an answer by then. To run Diablo without the gateway, set `GATEWAY_URL` empty and `HF_TOKEN`; every call then goes to the Hugging Face router under that cap. The gateway is public at https://github.com/Raghavendra1729-cell/llm-gateway; the gateway is live at https://gateway-raghav.duckdns.org and Diablo runs next to it on the same VM.

## How it works

```
browser --POST /v1/chat/stream--> route (src/api/chat.py)
                                  -> service (src/services/chat_service.py)
                                       -> retriever -> Qdrant (dense + BM25)
                                       -> code reader -> GitHub, file at the indexed commit
                                       -> llm client -> gateway :8100 -> Hugging Face router, then Sasta Ollama :8000
phone (Vapi) --POST /chat/completions--> the same service
GitHub push webhook -> Postgres job queue -> index worker -> Qdrant
```

- **The index holds prose, not code**: my notes, READMEs and one short card per source file. Code is read from GitHub at the indexed commit when a question needs it. I did not embed code chunks because a character splitter cut code in the middle of functions and the chunks went stale between pushes.
- **Search is dense plus BM25**, merged with reciprocal rank fusion in Python. I kept BM25 because it finds short exact words like CGPA or CodeChef that carry little meaning to the embedding. I did not use Qdrant's server-side fusion because its order for tied scores changed between runs, which made the eval gate flaky.
- **The top 6 results go to the model.** Top 4 is faster (the latency numbers above), but on the tune questions it found the right file less often.
- **Facts about me come from the index, not the prompt.** My notes in `backend/data/` are read from the checkout, so their sources link to `HEAD`; repo files link to the indexed commit.
- **Private matters are refused before the model is called**, because a prompt rule alone once let a salary question be answered from a field in a school project. A question my notes do not cover gets a different sentence, so a recruiter can tell "he keeps that private" from "nobody wrote it down".

[docs/DESIGN.md](docs/DESIGN.md) walks through a web question, a phone call and a push step by step. [docs/DECISIONS.md](docs/DECISIONS.md) has each choice with what I turned down and why. [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) says what it has to do, [docs/incidents.md](docs/incidents.md) what went wrong while building it, and [chat-ui/README.md](chat-ui/README.md) covers the chat UI.

## What is not done yet

- The GitHub deploy workflow has not run yet (`DEPLOY_ENABLED` is off). I deployed by running `scripts/deploy.sh` on the VM over ssh.
- No answer-quality run with a real model: the eval's answer thresholds are 0 and check nothing.
- Follow-up questions are not covered by the retrieval eval.
- No automated browser test of the chat UI.
- Push to index is built and tested with GitHub faked; no real webhook is registered, so there is no push-to-searchable time.
- Voice works in tests with requests shaped like Vapi's, and on the live site with a request I sent by hand. The Vapi assistant exists and is attached to the number, but no real call has been made.
- The small model sometimes answers a follow-up weakly even when the right context is retrieved.
- Answers can be wrong. In the live checks with the local 3B model one of three voice answers was wrong ([live-checks.md](backend/eval/results/live-checks.md)), and an acceptance test with recruiter-style questions on the connected stack got answers that made something up ([docs/incidents.md](docs/incidents.md)).

Built with FastAPI, Qdrant, Postgres, fastembed, React with TypeScript and Tailwind, Vapi, Cal.com and Docker.
