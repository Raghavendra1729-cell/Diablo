# Diablo

Diablo is a chat agent that answers questions about my work: my projects, the code in my GitHub repos, my coding profiles and my education. Under each answer are the files and lines the model was given for it, so you can check it.

**Live:** https://diablo-raghav.duckdns.org. No login. Ask a question, or [paste a job description](https://diablo-raghav.duckdns.org/match) and see point by point what my files back up.

**Tested:** on 28 December 2026, 72 of 78 held-out questions passed every check on the live site ([how](docs/TESTING.md#tools-and-answers-196-questions)).

![The chat page on the live site: a question about failover in the gateway, the answer, the files under it and the time it took](docs/images/answer.png)

I built it because a recruiter does not have time to read twenty repos, and a resume line like "built a multithreaded HTTP server" says nothing about how well.

## Ask a question

- "What are his current competitive programming ratings?" It reads Codeforces, LeetCode, AtCoder and CodeChef at that moment.
- "What is he building right now?" It reads GitHub.
- "Explain how his llm-gateway project works." It searches the index and reads the code.
- "Is he free tomorrow at 4 pm?" It checks my calendar, in IST, and can book a call.

Under each answer, "How this was answered" shows the time of every step and every passage the model was given. Anything that is not about me gets a one-line no.

## Check a job description

Paste one at [/match](https://diablo-raghav.duckdns.org/match), and it is checked in three steps:

1. The model takes up to eight points out of it, such as "PostgreSQL" or "rate limits for an API".
2. The server searches my repos and notes for each point.
3. The model says which passages back a point. The server throws away every claim that does not name a passage found for that point, and shows "No proof found" instead.

Years of experience, the start date and the salary are questions for me, not for my files. Every result says so, and lists the ones that the model found in the text. My server does not store the pasted text.

![The job match page: 5 of 7 points are backed by his work, and for each point the verdict, one reason and links to the files](docs/images/match.png)

This is the example text of the page, checked on the live site on 29 December 2026. The two points without proof are Kafka and Ansible.

## Results

| What | Result | Measured |
|---|---|---|
| Answers that pass every check: the tool, the live number, the facts, and a no where one is due | 72 of 78 held-out questions (0.92, 95% interval 0.84 to 0.96), p50 1.7 s per answer | [One run on the live site](docs/TESTING.md#tools-and-answers-196-questions), 28 December 2026, version `2b368e0`, before the fixes these questions led to. The questions are the project's own, none come from visitors |
| A pasted job description gets the right verdicts | 42 of 53 checks on 7 made-up texts (0.79, 95% interval 0.67 to 0.88). None of the 14 things that are nowhere in my repos was called backed. The weak part is the list of things to ask me | [One run on the live site](docs/TESTING.md#job-match), 29 December 2026, version `13ac65f` |
| The search has a right file in its top 6 | 23 of 32 held-out questions (0.72, 95% interval 0.55 to 0.84), MRR 0.50 | [Retrieval eval](docs/TESTING.md#retrieval-eval), 15 December 2026 |
| From a push to searchable | p50 7.9 s, p95 81.8 s | [59 pushes in 30 days](docs/TESTING.md#push-to-searchable), 29 December 2026 |
| Finding the sources for a new question, live | median 483 ms before and 69 ms after I kept the text of source files in the index | [The same 4 questions](docs/TESTING.md#speed-of-an-answer), one run before and two after |
| First paint on a simulated phone | 2.94 s before and 1.10 s after I split and compressed the page | [Median of 5 loads](docs/TESTING.md#page-load), localhost |

## How it works

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
    <img src="docs/images/architecture.svg" alt="How Diablo answers one question. A visitor asks, and one FastAPI process answers in five steps: it checks the question, gets live data if the question needs it, searches notes, docs and code in Qdrant, calls the model through the LLM Gateway, and streams the answer with its sources. A trace is saved in Postgres. In the background, a push to GitHub starts an index job that updates Qdrant.">
  </picture>
</p>

The blue line is one question and its answer. When a question needs live data, steps 2 and 3 run at the same time.

1. **Check.** Private and off-topic questions get a fixed reply, without a search or a model call.
2. **Live data.** For ratings or recent work, the server itself runs the right tool before the model writes anything.
3. **Search.** The index holds prose: READMEs, my short notes and one card per source file. A dense and a BM25 search are merged with reciprocal rank fusion, because BM25 finds short exact words the embedding misses. For a code question the server then reads the file itself and gives the model the 80 lines that fit.
4. **Model.** All model calls go through [my LLM gateway](https://github.com/Raghavendra1729-cell/llm-gateway), which has the keys, the rate limits and the daily budget.
5. **Answer.** It is streamed with its sources. A trace with the times and the files, without any message text, goes to Postgres.

A push to one of my repos updates the index, and a [new public repo](docs/TOOLS_AND_INDEXING.md#how-a-new-repo-gets-in) is added within about an hour. A call is booked only after a yes to a question the server itself asked, so the model cannot book anything alone.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) follows one question step by step and says what happens when a part fails. There is also a phone line through Vapi, which is experimental.

## Run it

You need Docker with Compose, and no keys: the mock model only repeats its context.

```bash
docker compose up -d --build
docker compose exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
```

Then open http://localhost:8200. The second command fills the index from my public repos at fixed commits. If GitHub's rate limit stops it, put a `GITHUB_TOKEN` in `backend/.env`, run both commands again, and it goes on.

[docs/OPERATIONS.md](docs/OPERATIONS.md#running-it-on-a-laptop) shows how to run it with a real model or without Docker.

## Tests and deployment

With the [venv from OPERATIONS.md](docs/OPERATIONS.md#api-without-docker-and-the-ui-dev-server):

```bash
(cd backend && .venv/bin/pytest -q -m "not integration")
(cd chat-ui && npm ci && npm test)
```

More than 1,500 automated tests run on every push to `main` and on every pull request: backend, UI and deploy script, and integration tests with a real Postgres and Qdrant. The same run has the retrieval eval, which fails when the search [drops under a fixed minimum](docs/TESTING.md#the-gate).

When all of it passes, CI builds one image, scans it, pushes it to ghcr.io and tells the server over ssh which one to pull. The server checks the health and the version of the new container, and puts the old one back by itself if a check fails.

The server is a free Oracle Cloud VM (2 ARM cores, 12 GB) with Docker Compose, and it also runs the gateway. Prometheus, Grafana and Loki watch both apps, and [one dashboard is public](https://gateway-raghav.duckdns.org/grafana).

## Docs

| File | What is in it |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | One question step by step, what happens when a part fails, where it runs |
| [TOOLS_AND_INDEXING](docs/TOOLS_AND_INDEXING.md) | The live tools, the index, how a push updates it |
| [DECISIONS](docs/DECISIONS.md) | What I chose, what I turned down, and what it costs |
| [TESTING](docs/TESTING.md) | How each number was measured, and the tests |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | From `git push` to live, rollback, a new server from zero |
| [OPERATIONS](docs/OPERATIONS.md) | What to do when something is wrong, backups, running it on a laptop |
| [API](docs/API.md) | Requests, stream events, errors, booking |
| [REQUIREMENTS](docs/REQUIREMENTS.md), [incidents](docs/incidents.md) | What it has to do, what went wrong |
| [chat-ui](chat-ui/README.md) | The React app |

My other two projects are the [LLM gateway](https://github.com/Raghavendra1729-cell/llm-gateway) that every model call here goes through, and [Sasta Ollama](https://github.com/Raghavendra1729-cell/sasta-ollama), a model server for my Mac.

## More screens

| The metrics page | On a phone |
|---|---|
| ![The metrics page: 72 of 78 test questions passed, 1.3 s to the first word, 7.9 s from push to searchable, 325 answers given, and how the parts fit together](docs/images/metrics.png) | ![The first screen of the chat on a phone, with three example questions and three measured numbers](docs/images/phone.png) |
