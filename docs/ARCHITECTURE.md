# Architecture

How Diablo answers, what happens when a part of it fails, and where it runs. What is in the index and how a push updates it is in [TOOLS_AND_INDEXING.md](TOOLS_AND_INDEXING.md), and how a commit gets onto the server is in [DEPLOYMENT.md](DEPLOYMENT.md).

## Picture

Answering a question. The routes are thin: they call a service, and the service calls the part that knows how to talk to each outside system. The names on the arrows are these parts.

```mermaid
flowchart LR
  V["Visitor:<br/>/v1/chat/stream<br/>/v1/match/stream"] --> S
  C["Caller, via Vapi:<br/>/chat/completions"] --> S
  S["Diablo: routes<br/>and services"]
  S -->|"retriever, code reader"| Q[("Qdrant")]
  S -->|"live tools, cached"| CP["coding sites<br/>and GitHub"]
  S -->|"calendar tools, cached"| CC["Cal.com"]
  S -->|"traces, index dates"| PG[("Postgres")]
  S -->|"llm client"| GW["LLM gateway"]
  S -.->|"gateway down and<br/>HF_TOKEN set"| HF["Hugging Face<br/>router"]
```

Keeping the index current. The webhook only queues a job, and the worker does the slow part in the same container.

```mermaid
flowchart TB
  GH["GitHub"] -->|"signed push<br/>webhook"| WH["webhook route"]
  WH -->|"queue a job"| PG[("Postgres")]
  PG -->|"claim a job"| W["index worker<br/>loop"]
  GH -->|"head, changes,<br/>files, repo list"| W
  W -->|"items"| Q[("Qdrant")]
```

## The parts

| Part | Responsibility |
|---|---|
| `src/api/` | FastAPI routes: parse the request (Pydantic models), call a service, shape the response. The error messages the visitor sees are in `errors.py` |
| `src/services/` | The logic: `chat_service` (one question from start to end), `match_service` (one job description), `booking`, and one service each for webhook, admin, status, live and trace |
| `src/retrieval/` | `retriever` (search and fusion), `query` (follow-ups), `code_reader` (which file and which lines), `citations` (which sources to list) |
| `src/tools/` | `live_router` (spots live questions), the coding-site, GitHub and calendar tools, `tool_executor` |
| `src/llm/` | `llm_client` (gateway first, direct fallback), `reply_stream` (holds back tool lines), `output_parser` |
| `src/indexing/` | `github`, `cards`, `chunker`, `indexer`, and `worker`, the loop that takes jobs from Postgres |
| `src/vectordb/`, `src/db/` | Qdrant and Postgres, plain SQL |
| `src/config.py` | The only place in `src/` that reads the environment and `config.yaml` |
| `chat-ui/` | The React app, served by the same container ([chat-ui/README.md](../chat-ui/README.md)) |

## A web question, step by step

Not every message reaches the model. The checks run from top to bottom, and the calendar one only when booking is set up.

```mermaid
flowchart TD
  M["Message"] --> G{"Injection, off-topic<br/>or private?"}
  G -->|"yes"| F["Fixed sentence,<br/>no search, no model"]
  G -->|"no"| C{"Only asks if a day or time<br/>is free, or to book?"}
  C -->|"yes"| S["The server asks Cal.com<br/>and answers, no model"]
  C -->|"no"| R{"Asks to sum up<br/>this chat?"}
  R -->|"yes"| H["No search,<br/>the history only"] --> A["The model answers"]
  R -->|"no"| L{"Ratings, submissions or<br/>recent GitHub work?"}
  L -->|"yes"| T["Live tool and search<br/>at the same time"] --> A
  L -->|"no"| Q["Search"] --> A
```

For a question that does reach the model, this is the order of the calls and of the events the browser gets. The live tool and the search do not wait for each other, and saving the trace does not hold up the answer.

```mermaid
%%{init: {"sequence": {"width": 120, "actorMargin": 20}}}%%
sequenceDiagram
  participant B as Browser
  participant D as Diablo
  participant L as Live tool
  participant Q as Qdrant
  participant G as LLM gateway
  B->>D: POST /v1/chat/stream
  D-->>B: meta, status retrieving
  Note over D: guardrails,<br/>calendar check
  par live data, if needed
    D->>L: run the tool
    L-->>D: LIVE DATA
  and the search
    D->>Q: dense and BM25 search
    Q-->>D: best 12 of each
    Note over D: fuse the lists,<br/>keep the top 6
    D->>Q: read up to two files
    Q-->>D: their text
  end
  Note over D: index dates<br/>from Postgres
  D-->>B: status writing
  D->>G: context and question
  G-->>D: text
  D-->>B: token, many times
  opt the model wrote a TOOL line
    Note over D: check it,<br/>run the tool
    D->>G: tool result, last call
    G-->>D: text
    D-->>B: token, many times
  end
  Note over D: save the trace,<br/>do not wait
  D-->>B: sources, then done
```

### Before the search

1. **Request.** `POST /v1/chat/stream` checks the body and sends `meta` with the request id, then `status: retrieving`.
2. **Guardrails.** A list of patterns catches common prompt injection, off-topic requests and private matters (pay, age, religion and the like). They get a fixed sentence, without a search or a model call. The history comes from the browser, so an earlier question that these patterns would refuse is left out of what the model sees, together with its reply.
3. **Calendar questions.** A message that only asks whether a day or a time is free ("Is 4 pm free tomorrow?"), or only says it wants to book, never reaches the model. The server looks the day up in Cal.com and answers.

### Finding the context

4. **Live data.** `live_router` checks whether the question is about ratings and submissions (Codeforces, LeetCode, AtCoder, CodeChef) or recent GitHub work. If so, the matching tool runs while the search is running, and its result goes first in the context as `LIVE DATA`.
5. **Follow-ups.** A short question, or one with a word such as "it" ("and its tests?"), gets the repo the conversation was about and the last two questions in front of it, for the search only. This needs no model call. A message that asks for a summary of the chat itself skips the live tools and the search.
6. **Search.** The query is embedded twice (bge-small dense, BM25 sparse). Both searches run in Qdrant and are merged with reciprocal rank fusion, and the top 6 stay ([the search as a picture](TOOLS_AND_INDEXING.md#how-the-index-is-searched)).
   - The filter keeps my own work, plus items of any repo the question names.
   - If none of the 6 is from my notes, my best note takes the last place.
   - A message with three to six questions is searched one question at a time, up to 8 chunks.
7. **Code.** The code reader takes the first two file cards and swaps each for an 80-line window of the real file at the indexed commit. It does nothing when the top item is one of my notes.
   - The window starts at a symbol the question names, or else where most of its words appear.
   - With fewer than two cards in the results it adds cards from the repo most results come from.
   - The text of the file is kept with the card, so this does not wait for GitHub. Only when that text is missing is the file read from raw.githubusercontent.com.

### The answer

8. **Model.** The call streams through the gateway under the alias `main`, and the text goes to the browser as `token` events. A line starting `TOOL: {json}` is held back and never shown.
   - The system message is the same for every question. The date, the `<context>` block and the question go in the last user message, so the model server can reuse the cached prompt.
   - One line of the context says when each repo in it was indexed, and at which commit.
9. **Tools.** The model can ask for one tool. The server checks the line and runs the tool, and the model answers once more, so there are at most two model calls.
   - When a tool fails, the model is told so, and the prompt says to give no number then.
   - A meeting is booked only after a yes to a question that the server itself asked ([the conditions](API.md#booking)).
   - A reply that says a time is free when no lookup ran is replaced by a request to pick a day.
10. **Sources and done.** `sources` lists the chunks of the repos and files that the answer or the question names, not everything the model was given. `done` carries the final text, what kind of reply it was and the timings ([API.md](API.md#chat)).
11. **Trace.** Timings, sources and tool calls are saved in the background, without any message text.

## A job description, step by step

`POST /v1/match/stream` checks a pasted job description against my files. It uses the search, the model client and the event stream of the chat.

1. **Read.** The `small` model lists what the text asks for. For each point it gives one to three words to look for, and says whether files can show it. Up to 8 points are checked. Up to 5 others, such as years of experience or the place, are listed as things to ask me.
2. **Search.** Each point goes through the same search as a question. The search always finds something, so a passage stays only when it is from my own files and has one of the words of the point in it. A point keeps up to 3 passages, and every passage gets a number.
3. **Check.** The `main` model gets the points with their passages. It answers with a verdict, one reason and the numbers of the passages it used.
4. **Keep what has a source.** The server drops every number that does not belong to the point. "Backed" or "partly" with no passage left becomes "No proof found", and so does a point the search found nothing for.

That is two model calls, and one more when a reply is not the JSON it should be. The whole match has 60 seconds. When the visitor leaves, the model call stops.

A match does not count as a chat answer. Its trace has the times and the files that were found, and nothing of the pasted text.

## Voice

The phone line is experimental. It goes through Vapi, which turns speech into text and back, and calls `POST /chat/completions` with a shared secret ([API.md](API.md#voice)).

- **Same service.** It is the same chat service with a voice prompt, a 400-token cap and no `read_file`. Greetings and one-word replies skip the search.
- **Emails.** Rules turn a spoken address into a written one, and the `small` model tries when they cannot.
- **Speech.** Each piece is sent as the model writes it, without markdown. When nothing was said after 20 seconds, a short spoken line is sent.
- **Errors** are a short spoken line with HTTP 200, so the call does not drop.

## Data

- **Qdrant** has the index, in one collection with two named vectors: `dense` (384 numbers) and `sparse` (BM25). Each item has repo, path, commit, lines, kind, origin and text. The card of a source file also holds the text of that file, which is not searched.
- **Postgres** has the repo list, the webhook deliveries, the index jobs and the traces ([the tables](TOOLS_AND_INDEXING.md#the-postgres-tables)).
- **Files:** `backend/repos.yaml` (the repo list), `backend/data/` (my notes), `backend/eval/` (questions, pinned corpus, results).

## When a part fails

| Down | What happens |
|---|---|
| Gateway | With `HF_TOKEN` set, a direct call to the Hugging Face router, capped per minute. Without it, as on my server, the visitor gets `model_busy` when the first text does not come in time, and `model_unavailable` when the gateway refuses the connection or answers a 5xx ([the branches](DECISIONS.md#model-calls-gateway-first-direct-fallback)) |
| Postgres | Chat still answers, without traces. The webhook returns 500, and the next push or the hourly check catches up. `/ready` fails |
| Qdrant | Answers go on without retrieved context, so live and calendar questions still work. The job match stops with an error, because without passages it would say that I have done nothing. `/ready` fails |
| GitHub | Index jobs retry with growing pauses, and a rate limit waits until its reset time. Code questions use the text kept in the index |
| A coding site | That site shows as unavailable, the others still answer, and the reply says it could not be fetched |
| Cal.com | The calendar routes return 502. Without a key they return 503 "Booking is unavailable right now." |
| Index worker | Its job goes back to the queue. Chat goes on with the old index |

## Where it runs

One free Oracle Cloud VM (arm64, 2 cores, 12 GB) runs both of my services with Docker Compose, as two Compose projects. One Caddy serves both host names over HTTPS.

- The gateway project (`/srv/gateway`) has the gateway, its databases, Caddy and the monitoring.
- The Diablo project (`/srv/diablo`) has the app, Postgres and Qdrant.

```mermaid
flowchart TB
  U["Visitors"] -->|"HTTPS"| C
  subgraph D["diablo project"]
    DB["diablo app"]
    DB --> PG2[("Postgres")]
    DB --> QD[("Qdrant")]
  end
  subgraph G["gateway project"]
    C["Caddy"]
    C -->|"gateway host"| GW["gateway"]
    C -->|"/grafana,<br/>one dashboard"| M["Monitoring stack"]
    GW --> PG1[("Postgres")]
    GW --> R[("Redis")]
  end
  C -->|"diablo host"| DB
  DB -->|"model calls,<br/>through caddy:8081"| GW
  GW -->|"HTTPS"| HF["Hugging Face<br/>router"]
```

- **Request path.** Visitor, Caddy, Diablo, `caddy:8081`, gateway, Hugging Face router. Diablo reaches the gateway through a second Caddy listener that publishes no host port. That way the gateway only sees an `X-Forwarded-For` header that Caddy wrote, not one a container made up.
- **Networks.** `edge` has Caddy and the Diablo app only. `monitor` has Prometheus and the Diablo app only, so Prometheus can scrape `diablo:8200`. `backend` is internal to this project (app, Postgres, Qdrant). The Diablo project publishes no host port.
- **Ports.** Only 22, 80 and 443 answer from outside. `/metrics` answers 404 on both public host names.
