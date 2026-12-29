# Diablo

Diablo is a chat agent that answers questions about my work: my projects, the code in my GitHub repos, my coding profiles and my education. Under each answer are the files and lines the model was given for it, so you can check it.

**Live:** https://diablo-raghav.duckdns.org. No login. Ask a question, or [paste a job description](https://diablo-raghav.duckdns.org/match) and see point by point what my files back up.

**Tested:** on 28 December 2026 the live site answered 72 of 78 held-out questions fully right ([how](docs/TESTING.md#tools-and-answers-196-questions)).

![The chat page on the live site: a question about failover in the gateway, the answer, the files under it and the time it took](docs/images/answer.png)

I built it because a recruiter does not have time to read twenty repos, and a resume line like "built a multithreaded HTTP server" says nothing about how well.

## Ask a question

Click one of the example questions, or type your own:

- "What are his current competitive programming ratings?" It reads Codeforces, LeetCode, AtCoder and CodeChef at that moment.
- "What is he building right now?" It reads GitHub.
- "Explain how his llm-gateway project works." It searches the index and reads the code.
- "Is he free tomorrow at 4 pm?" The server checks the calendar itself. Times are in IST.

Under each answer, "How this was answered" shows the time of every step and every passage the model was given. Anything that is not about me gets a one-line no.

## Check a job description

Paste a job description at [/match](https://diablo-raghav.duckdns.org/match), and it is checked in three steps:

1. The model takes up to eight points out of the text, such as "PostgreSQL" or "rate limits for an API".
2. The server searches my repos and notes for each point.
3. The model says which passages back a point. The server throws away every claim that does not name a passage found for that point, and shows "No proof found" instead.

What files cannot show, such as years of experience, the place or the salary, is listed apart as things to ask me. My server does not store the pasted text.

![The job match page: 6 of 8 points are backed by his work, and for each point the verdict, one reason and links to the files](docs/images/match.png)

This is the example text of the page, checked on my laptop with a small 3B model on 29 December 2026.

## Results

| What | Result | Measured |
|---|---|---|
| Answers that are fully right: the right tool, the live number, the facts, a no where a no is due | 72 of 78 held-out questions (0.92, 95% interval 0.84 to 0.96), p50 1.7 s per answer | [Tools and answers](docs/TESTING.md#tools-and-answers-196-questions): one run on the live site, 28 December 2026, on version `2b368e0`, before the fixes these questions led to. The questions are the project's own, none come from visitors |
| The search has a right file in its top 6 | 23 of 32 held-out questions (0.72, 95% interval 0.55 to 0.84), MRR 0.50 | [Retrieval eval](docs/TESTING.md#retrieval-eval), 15 December 2026 |
| A push is searchable | p50 7.9 s, p95 81.8 s | [Push to searchable](docs/TESTING.md#push-to-searchable): 59 pushes in 30 days, 29 December 2026 |
| Finding the sources for a new question, live | median 483 ms before and 69 ms after I kept the text of source files in the index | [Speed of an answer](docs/TESTING.md#speed-of-an-answer): the same 4 questions, one run before and two after |
| First paint on a simulated phone | 2.94 s before and 1.10 s after I split and compressed the page | [Page load](docs/TESTING.md#page-load), median of 5, localhost |

## How it works

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
    <img src="docs/images/architecture.svg" alt="How Diablo answers one question. A visitor asks, and one FastAPI process answers in five steps. 1, Check: a private or off-topic question gets a fixed reply. 2, Live data: it asks the coding sites, GitHub or Cal.com, only when the question needs it. 3, Search: it finds notes and docs in Qdrant, then the code. 4, Model: the LLM Gateway passes the call on to Hugging Face. 5, Answer: it is streamed to the visitor with its sources, and a trace is saved in Postgres. In the background, a push to GitHub starts an index job, and the index worker, in the same process, reads what changed and updates Qdrant.">
  </picture>
</p>

The blue line is one question and its answer. When a question needs live data, steps 2 and 3 run at the same time.

1. **Check.** A list of patterns gives private and off-topic questions a fixed reply, without a search or a model call.
2. **Live data.** A small router on the server spots questions about ratings or recent work and runs the tool before the model writes anything. The prompt tells the model to take numbers only from that data.
3. **Search.** The index holds prose: READMEs, my short notes and one card per source file. A dense and a BM25 search are merged with reciprocal rank fusion, because BM25 finds short exact words the embedding misses. For a code question the server then reads the file itself, at the indexed commit, and gives the model the 80 lines that fit the question.
4. **Model.** All model calls go through [my LLM gateway](https://github.com/Raghavendra1729-cell/llm-gateway), which has the keys, the rate limits and the daily budget.
5. **Answer.** It is streamed with its sources. A trace with the times and the files, and no message text, goes to Postgres.

The bottom row keeps the index up to date: a push to one of my repos updates it, and a [new public repo](docs/TOOLS_AND_INDEXING.md#how-a-new-repo-gets-in) is added within about an hour.

Booking a call needs a yes. The server keeps its own record that it asked this visitor to confirm, so the model cannot book anything alone.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) follows one question step by step and says what happens when a part fails. There is also a phone line through Vapi, which is experimental.

## Run it

You need Docker with Compose. No keys: this uses a mock model that repeats its context, which shows the whole pipeline.

```bash
docker compose up -d
docker compose exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
```

Then open http://localhost:8200. The second command fills the index from my public repos at fixed commits. GitHub allows 60 calls an hour without a token. If the command stops with a rate limit message, put a `GITHUB_TOKEN` in `backend/.env`, run `docker compose up -d` again so that the container gets it, and repeat the command.

To run it with a real model through the gateway, or without Docker, see [docs/OPERATIONS.md](docs/OPERATIONS.md#running-it-on-a-laptop).

## Tests and deployment

With the [venv from OPERATIONS.md](docs/OPERATIONS.md#api-without-docker-and-the-ui-dev-server):

```bash
(cd backend && .venv/bin/pytest -q -m "not integration")
(cd chat-ui && npm ci && npm test)
```

More than 1,500 automated tests run on every push to `main` and on every pull request: backend and UI tests, integration tests with a real Postgres and Qdrant, and the tests of the deploy script. The same run has the retrieval eval, which fails when the hit rate on the held-out questions drops under 0.59 or the MRR under 0.41, and a Trivy scan.

When a push to `main` passes all of it, CI builds one arm64 image, scans it and pushes it to ghcr.io. Then it sends the digest over ssh. The server pulls that image, checks its health and version, and puts the old version back by itself if a check fails.

It runs next to the gateway on one free Oracle Cloud VM (2 ARM cores, 12 GB) with Docker Compose. Prometheus, Grafana and Loki watch both apps, and [one dashboard is public](https://gateway-raghav.duckdns.org/grafana).

## Docs

| File | What is in it |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | One question step by step, the job match, the parts, failures, and where it runs |
| [TOOLS_AND_INDEXING](docs/TOOLS_AND_INDEXING.md) | The live tools, the index, how a push updates it, and the Postgres tables |
| [DECISIONS](docs/DECISIONS.md) | Each choice, what I turned down and why |
| [TESTING](docs/TESTING.md) | The tests, the evals and how each number was measured |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | From `git push` to live, rollback, settings, a new server from zero |
| [OPERATIONS](docs/OPERATIONS.md) | Running it locally, metrics, alerts, backups, logs, what to do when something fails |
| [API](docs/API.md) | Requests, stream events, errors, and booking |
| [REQUIREMENTS](docs/REQUIREMENTS.md), [incidents](docs/incidents.md) | What it has to do, and what went wrong |
| [chat-ui](chat-ui/README.md) | The React app |

My other two projects are the [LLM gateway](https://github.com/Raghavendra1729-cell/llm-gateway) that every model call here goes through, and [Sasta Ollama](https://github.com/Raghavendra1729-cell/sasta-ollama), a model server for my Mac.

## More screens

| The metrics page | On a phone |
|---|---|
| ![The metrics page: 72 of 78 test questions right, 1.3 s to the first word, 7.9 s from push to searchable, 323 answers given, and how the parts fit together](docs/images/metrics.png) | ![The first screen of the chat on a phone, with three example questions and three measured numbers](docs/images/phone.png) |
