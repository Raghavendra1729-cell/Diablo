# Diablo

**Live:** https://diablo-raghav.duckdns.org (chat) and https://diablo-raghav.duckdns.org/status (its metrics, read only)

Diablo answers questions about me: my projects, my GitHub repos and their code, my competitive programming profiles, my education, and booking a call with me. Ratings, recent submissions and what I pushed lately are fetched live when someone asks, so they are never older than a few minutes. Questions about code are answered from an index of my repos, and each answer lists the files it used. Anything not about me (general coding help, homework, other people) gets a one-line no.

![The chat page: a question about how the gateway handles failover, answered from the index with the files it used listed under Sources](docs/images/answer.png)

I built it because a recruiter does not have time to read twenty repos, and a resume line like "built a multithreaded HTTP server" says nothing about how well.

## Try it

Open the live link and click one of the example questions on the right, or ask:

- "What are his current competitive programming ratings?" (live, from Codeforces, LeetCode, AtCoder and CodeChef)
- "What is he building right now?" (live, from GitHub)
- "Explain how his llm-gateway project works" (from the index, with the files it read)
- "I'd like to book a call with him" (Cal.com, times in IST)

### Metrics, limits and timing

- Under each answer there is a line with what was searched, the sources used, and the times: search, first word, total. "How this was answered" opens the time per step and every passage the search found, with its file and score, and marks the ones listed as sources.
- The Metrics page (`/status`) starts with four numbers and the path of one question through Diablo, the gateway and the model. Below that are speed, usage, live lookups, search quality, how fresh the index is, the providers and my public profiles. It counts answers, not visitors, and my own test questions are in there. Traces are deleted after 30 days, so no count goes back further.
- There are two limits: questions per minute for each visitor, and one token budget per day for the whole site. My gateway enforces both and does not tell Diablo how big they are, so the page explains them without a number. If you reach one, the chat keeps your question, counts down, and then lets you send it again.

| Empty chat with the guide on the right | On a phone |
|---|---|
| ![Empty chat](docs/images/chat.png) | ![Phone](docs/images/phone.png) |

Screenshots from the live site on 2026-12-26. I hid the voice number in them.


## How it works

```
visitor -> Caddy (HTTPS) -> Diablo (FastAPI)
             live question?  -> router runs a live tool (coding sites, GitHub), cached 5-10 min
             code question?  -> Qdrant (dense + BM25) over my repos -> code read from GitHub at the indexed commit
             then            -> my LLM gateway -> Hugging Face router
GitHub push webhook -> job queue in Postgres -> index worker (one job at a time) -> Qdrant
hourly: look for new repos and repos that missed a push
```

- **Live data beats notes.** A small router on the server spots questions about ratings, submissions or recent work and runs the tool before the model writes anything. The model is told to take numbers only from that live data and to say "I couldn't fetch it right now" when a site is down. Details: [docs/TOOLS_AND_INDEXING.md](docs/TOOLS_AND_INDEXING.md).
- **The index holds prose, not code**: READMEs, my short notes and one card per source file. Code is read from GitHub at the indexed commit when a question needs it.
- **Search is dense plus BM25**, merged with reciprocal rank fusion, because BM25 finds short exact words that the embedding misses.
- **Off-topic and private questions are refused before the model is called**, so they cost no tokens.
- It calls my LLM gateway (https://gateway-raghav.duckdns.org, code at https://github.com/Raghavendra1729-cell/llm-gateway), which holds the keys, rate limits and the daily budget. Both run on one Oracle Cloud free-tier VM.

## How it is deployed

```
git push main -> CI (tests, lint, retrieval eval gate, Trivy repo scan)
              -> build the image once (arm64), Trivy-scan it, push to ghcr.io by digest
              -> deploy job: ssh with a one-command key -> pull by digest -> health check
              -> rolls back to the previous image by itself if health or the public check fails
```

One VM, so a deploy restarts the app for a few seconds; there is no blue/green or staging. The full pipeline, failure paths and what I ran: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Quick start (run it locally)

You need Docker with Compose. Tests and running the API outside Docker need Python 3.13, and the chat UI needs Node 24 (what CI and the Dockerfile use).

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

Ports can be moved with `DIABLO_PORT`, `DIABLO_PG_PORT`, `DIABLO_QDRANT_PORT` and `DIABLO_MOCK_PORT` if something else is on 8200, 5434, 6335 or 8300. `docker compose down` stops it; add `-v` to drop the index too. The local compose project is called `diablo-dev`, so its volumes are separate from the production ones (`diablo_prod_pg`, `diablo_prod_qdrant`); a local volume from before that rename shows up as new.

**API without Docker, and the UI dev server.** With Postgres on 5434 and Qdrant on 6335 running (`docker compose up -d postgres qdrant mock-llm`):

```
cd backend
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
GATEWAY_URL=http://localhost:8300/v1 .venv/bin/uvicorn main:app --port 8200 --reload
cd ../chat-ui && npm install && npm run dev    # http://localhost:5175, proxied to 8200
```

For the real gateway, use `GATEWAY_URL=http://localhost:8100/v1 GATEWAY_KEY=<diablo key>` instead. Add `QDRANT_COLLECTION=diablo_eval` to answer from the eval collection. Check the wiring at http://localhost:5175/status: the gateway shows `up` with its provider list.

The production setup uses `docker-compose.prod.yml`, not the files above; see "How it is deployed".

## Measured results

- Live tools, 26 questions against the live site on 2026-12-17 ([tool_use.json](backend/eval/results/tool_use.json), `python -m eval.tool_use`): the right tool (or no tool) for 26 of 26, the live number in the answer for 9 of 10 (the miss was a long problem title the tool cut short, since fixed), 5 of 5 off-topic requests refused, client-side time per answer p50 1.6 s and p95 2.8 s. I wrote these questions while writing the router, so this shows the router covers these phrasings, not that it catches every way to ask.
- Push to searchable, real webhooks: p50 5.8 s and p95 37.3 s over the first five pushes, from `/v1/status`.
- Retrieval, holdout questions (measured on 2026-12-15, before I cut the ratings and project lists out of my notes on 2026-12-17): hit rate 0.72 (0.55 to 0.84, n=32), MRR 0.50. Full tables with intervals: [backend/eval/results/latest.md](backend/eval/results/latest.md). What I tried and dropped: [backend/eval/experiments.md](backend/eval/experiments.md).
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

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how a web question, a phone call and a push work step by step, and where it runs (the VM, networks and request path).
- [docs/TOOLS_AND_INDEXING.md](docs/TOOLS_AND_INDEXING.md): the live tools, their caches, and how the index stays fresh.
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): the environment, the pipeline from `git push` to live, credentials, settings, deploying and rolling back by hand, and what I ran.
- [docs/OPERATIONS.md](docs/OPERATIONS.md): monitoring and alerts, backups and restore, logs, TLS, and what to do when something fails.
- [docs/DECISIONS.md](docs/DECISIONS.md): each choice with what I turned down and why.
- [docs/TESTING.md](docs/TESTING.md): what was and was not measured or tested, including the deployment tests.
- [docs/API.md](docs/API.md): the request and event formats. [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md): what it has to do. [docs/incidents.md](docs/incidents.md): what went wrong while building it. [chat-ui/README.md](chat-ui/README.md): the chat UI.

## Limits

- One VM: every deploy restarts the app container, so requests fail for a few seconds. No blue/green, no canary, no staging environment.
- Pull requests and branch protection are not enforced. I push to `main` on a solo repo; CI still gates the image and the deploy.
- Alertmanager runs but has no receiver, so alerts show on its page and nothing is sent to me. Database backups are on the same VM unless I copy them off by hand. Qdrant is not backed up; it is rebuilt from GitHub.
- The container images on ghcr.io are public.
- I have not started this repo's deploy workflow by hand from GitHub; it has only run from pushes. Whether Oracle reclaims an almost idle instance on a Pay As You Go account is not verified.
- Diablo has no rate limiter of its own. Its gateway key allows 10 requests a minute per visitor and has a daily token budget.
- No answer-quality run with a real model: the eval's answer thresholds are 0 and check nothing.
- Follow-up questions are not covered by the retrieval eval. There is no automated browser test of the chat UI.
- Push webhooks are registered on every indexed repo (from my machine, since the server token has no hook scope). New repos are only found by the hourly poll, so a new repo can take up to an hour to show up.
- CodeChef has no API; its numbers come from the profile page and show as unavailable if the page changes.
- Voice works in tests with requests shaped like Vapi's, and on the live site with a request I sent by hand. The Vapi assistant exists and is attached to the number, but I have not made a real call. Booking is on and the availability lookup returned real slots, but I have not made a booking.
- The small model sometimes answers a follow-up weakly even when the right context is retrieved.
- Answers can be wrong. In the live checks with the local 3B model one of three voice answers was wrong ([live-checks.md](backend/eval/results/live-checks.md)), and an acceptance test with recruiter-style questions on the connected stack got answers that made something up ([docs/incidents.md](docs/incidents.md)).

Built with FastAPI, Qdrant, Postgres, fastembed, React with TypeScript and Tailwind, Vapi, Cal.com and Docker.
