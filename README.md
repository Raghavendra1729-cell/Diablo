# Diablo

Diablo is a chat agent that answers questions about me: my projects, the code in my GitHub repos, my coding profiles, my education, and booking a call with me. Every answer about a repo lists the files and lines it came from, so you can check it.

**Live:** https://diablo-raghav.duckdns.org (chat) and https://diablo-raghav.duckdns.org/status (its metrics). No login.

![The chat page on the live site: a question about failover in the gateway, the answer, the files it cites and the time it took](docs/images/answer.png)

I built it because a recruiter does not have time to read twenty repos, and a resume line like "built a multithreaded HTTP server" says nothing about how well.

## Try it

Click one of the example questions, or ask:

- "What are his current competitive programming ratings?" It reads Codeforces, LeetCode, AtCoder and CodeChef at that moment.
- "What is he building right now?" It reads GitHub.
- "Explain how his llm-gateway project works." It searches the index and reads the code.
- "Is he free tomorrow at 4 pm?" The server checks the calendar itself. Times are in IST.

Under each answer, "How this was answered" shows the time of every step and every passage the search found. Anything that is not about me gets a one-line no.

## Results

| What | Result | Measured |
|---|---|---|
| Search finds a right source in the top 6 | 23 of 32 held-out questions (0.72, 95% interval 0.55 to 0.84), MRR 0.50 | [Retrieval eval](docs/TESTING.md#retrieval-eval), 15 December 2026 |
| Tools and answers | 72 of 78 held-out questions passed every check (0.92, 95% interval 0.84 to 0.96), the right tool or no tool for 73 of 78; p50 1.7 s per answer | [Tools and answers](docs/TESTING.md#tools-and-answers-196-questions), one run on the live site, 28 December 2026; no questions from other people yet |
| A push is searchable | p50 5.8 s, p95 37.3 s over five real pushes | [Push to searchable](docs/TESTING.md#push-to-searchable) |
| Finding the sources for a new question, live | median 0.48 s before and 0.07 s after I kept the text of source files in the index, 4 and 8 questions | [Speed of an answer](docs/TESTING.md#speed-of-an-answer) |
| First paint on a simulated phone | 2.94 s before and 1.10 s after I split and compressed the page; 512 to 177 KB | [Page load](docs/TESTING.md#page-load), median of 5, localhost |

## How it works

```mermaid
flowchart LR
    V["Visitor"] -->|"HTTPS"| C["Caddy"] --> A["Diablo<br/>FastAPI"]
    A -->|"private or off-topic"| N["Fixed reply,<br/>no model call"]
    A -->|"is he free on a day?"| CAL["Cal.com"]
    A -->|"ratings, recent work"| T["Live tools: coding sites<br/>and GitHub, cached"]
    A -->|"search, then read the code"| Q[("Qdrant")]
    A -->|"context and question"| G["My LLM gateway"] --> M["Hugging Face router"]
    A -->|"traces"| P[("Postgres")]
    GH["GitHub push"] -->|"signed webhook"| J[("Job queue<br/>in Postgres")] --> W["Index worker"] --> Q
```

- **Live data beats notes.** A small router on the server spots questions about ratings or recent work and runs the tool before the model writes anything. The model may take numbers only from that data.
- **The index holds prose, not code chunks:** READMEs, my short notes and one card per source file. For a code question the server reads the file itself, at the indexed commit, and gives the model the 80 lines that fit the question.
- **It keeps itself up to date.** A push to one of my repos updates the index, and a [new public repo](docs/TOOLS_AND_INDEXING.md#how-a-new-repo-gets-in) is added within about an hour.
- **Search is dense plus BM25,** merged with reciprocal rank fusion, because BM25 finds short exact words the embedding misses.
- **The model cannot act alone.** Booking needs the server's own record that it asked this visitor to confirm, and a plain yes.
- **Limits live in one place.** All model calls go through [my LLM gateway](https://github.com/Raghavendra1729-cell/llm-gateway), which has the keys, the rate limits and the daily budget.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) follows one question step by step and says what happens when a part fails. There is also a phone line through Vapi, which is experimental.

## Run it

You need Docker with Compose. No keys: this uses a mock model that repeats its context, which shows the whole pipeline.

```bash
docker compose up -d
docker compose exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
```

Then open http://localhost:8200. The second command fills the index from my public repos at fixed commits. GitHub allows 60 calls an hour without a token, so put a `GITHUB_TOKEN` in `backend/.env` if it stops with a rate limit message.

To run it with a real model through the gateway, or without Docker, see [docs/OPERATIONS.md](docs/OPERATIONS.md#running-it-on-a-laptop).

## Tests and deployment

```bash
cd backend && .venv/bin/pytest -q -m "not integration"
cd chat-ui && npm test
```

Every push to `main` runs CI: backend and UI tests, integration tests with real Postgres and Qdrant, the retrieval eval, which fails when search gets worse than the recorded run, the tests of the deploy script, and a Trivy scan. Only when all of it passes, CI builds one arm64 image, scans it and pushes it to ghcr.io. The server pulls it by digest over ssh, checks its health and version, and puts the old version back by itself if a check fails.

It runs next to the gateway on one free Oracle Cloud VM (2 ARM cores, 12 GB) with Docker Compose. Prometheus, Grafana and Loki watch both apps, and [one dashboard is public](https://gateway-raghav.duckdns.org/grafana).

## Docs

| File | What is in it |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | One question step by step, the parts, failures, and where it runs |
| [TOOLS_AND_INDEXING](docs/TOOLS_AND_INDEXING.md) | The live tools, the index, how a push updates it, and the Postgres tables |
| [DECISIONS](docs/DECISIONS.md) | Each choice, what I turned down and why |
| [TESTING](docs/TESTING.md) | The tests, the retrieval eval and every measured number |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | From `git push` to live, rollback, settings, a new server from zero |
| [OPERATIONS](docs/OPERATIONS.md) | Running it locally, metrics, alerts, backups, logs, what to do when something fails |
| [API](docs/API.md) | Requests, stream events, errors, and booking |
| [REQUIREMENTS](docs/REQUIREMENTS.md), [incidents](docs/incidents.md) | What it has to do, and what went wrong |
| [chat-ui](chat-ui/README.md) | The React app |

My other two projects are the [LLM gateway](https://github.com/Raghavendra1729-cell/llm-gateway) that every model call here goes through, and [Sasta Ollama](https://github.com/Raghavendra1729-cell/sasta-ollama), a model server for my Mac.

## More screens

| The metrics page | On a phone |
|---|---|
| ![The metrics page: time to the first word, answers given, push to searchable, search hit rate, and how the parts fit together](docs/images/metrics.png) | ![The chat page on a phone](docs/images/phone.png) |
