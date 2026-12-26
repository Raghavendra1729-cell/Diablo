# Architecture

How the app works, and where it runs. How a commit gets there is in [DEPLOYMENT.md](DEPLOYMENT.md). What is in the index and how a push updates it is in [TOOLS_AND_INDEXING.md](TOOLS_AND_INDEXING.md).

## Picture

```mermaid
flowchart LR
  V["Visitor"] -->|"POST /v1/chat/stream, SSE"| API
  C["Caller, via Vapi"] -->|"POST /chat/completions"| API
  GH["GitHub"] -->|"signed push webhook"| API

  subgraph API["FastAPI container"]
    R["routes"] --> S["services"]
    S --> RET["retriever"]
    S --> CR["code reader"]
    S --> LT["live router and live tools"]
    S --> LLM["llm client"]
    S --> CAL["calendar tools"]
    W["index worker loop"]
  end

  RET --> Q[("Qdrant: dense and sparse")]
  CR -->|"text kept with the file card"| Q
  CR -.->|"only when the text is missing"| RAW["raw.githubusercontent.com"]
  LT -->|"cached"| CP["Codeforces, LeetCode,<br/>AtCoder, CodeChef"]
  LT -->|"cached"| GH
  W --> Q
  W -->|"head, changes, files, repo list"| GH
  S --> PG[("Postgres: repos, webhook_events,<br/>index_jobs, traces")]
  W --> PG
  LLM -->|"main and small aliases"| GW["LLM gateway"]
  LLM -.->|"gateway down and HF_TOKEN set"| HF["Hugging Face router"]
  CAL --> CC["Cal.com"]
```

## The parts

| Part | Responsibility |
|---|---|
| `src/api/` | Routes: parse the request (Pydantic models), call a service, shape the response. Messages the visitor sees are in `errors.py` |
| `src/services/` | The logic. `chat_service` (guardrails, search, model turns, tools, answer), `booking`, `webhook_service`, `admin_service`, `status_service`, `live_service`, `trace_service` |
| `src/retrieval/` | `retriever` (search and fusion), `query` (follow-ups), `code_reader` (which file and which lines), `citations` (which sources to list) |
| `src/tools/` | `live_router` (spots live questions), the coding-site, GitHub and calendar tools, `tool_executor` |
| `src/llm/` | `llm_client` (gateway first, direct fallback), `reply_stream` (holds back tool lines), `output_parser` |
| `src/indexing/` | `github`, `cards`, `chunker`, `indexer`, and `worker`, the loop that takes jobs from Postgres |
| `src/vectordb/`, `src/db/` | Qdrant and Postgres, plain SQL |
| `src/config.py` | The only place in `src/` that reads the environment and `config.yaml` |
| `chat-ui/` | The React app, served by the same container ([chat-ui/README.md](../chat-ui/README.md)) |

## A web question, step by step

1. `POST /v1/chat/stream` checks the body and sends `meta` with the request id, then `status: retrieving`.
2. **Guardrails.** A list of patterns catches common prompt injection, off-topic requests and private matters (pay, age, religion and the like) and answers with a fixed sentence, before any search or model call. The history comes from the client, so a user turn the same checks would refuse is left out of what the model sees, together with the replies after it.
3. **Calendar questions.** A message that only asks whether a day or a time is free ("Is 4 pm free tomorrow?") or only says it wants to book never reaches the model: the server looks the day up in Cal.com and answers.
4. **Live data.** `live_router` checks whether the question is about ratings, submissions or recent GitHub work. If so, the matching tool runs while the search is running, and its result goes first in the context as `LIVE DATA`.
5. **Follow-ups.** A short or pronoun question ("and its tests?") gets the repo the conversation was about and the last two questions in front of it, for the search only. No model call.
6. **Search.** The query is embedded twice (bge-small dense, BM25 sparse). Both searches run and are merged with reciprocal rank fusion. The filter keeps my own work, plus items of any repo the question names. The top 6 stay. If none of them is from my notes, my best note takes the last place. A message with three to six questions is searched one question at a time, up to 8 chunks.
7. **Code.** Unless the top item is one of my notes, the code reader takes the first two file cards and swaps each for an 80-line window of the real file at the indexed commit. A line longer than 400 characters is cut, because a generated file can be one line of 80,000. The window starts at a symbol the question names, or else where most of its words appear. The text is kept with the card, so this does not wait for GitHub. With fewer than two cards in the results it adds cards from the repo most results come from.
8. **Model.** The call streams through the gateway. The system message is the same for every question; the date, the `<context>` block and the question go in the last user message, so the model server can reuse the cached prompt. Text goes to the browser as `token` events. A line starting `TOOL: {json}` is held back and never shown.
9. **Tools.** A tool line is parsed and checked, the tool runs, and the model answers once more: at most two model calls. `book_meeting` books only when the previous reply was the exact confirmation for that slot and email, the server's own record says it asked this visitor for it in the last 15 minutes, and the visitor's message is a plain yes. A reply that says a time is free when no lookup ran is replaced by a request to pick a day.
10. **Sources and done.** `sources` lists the chunks of the repos and files that the answer or the question names, not everything the model was given. `done` carries the final text, what kind of reply it was and the timings ([API.md](API.md#chat)).
11. A trace with timings, sources and tool calls, but no message text, is saved in the background.

## Voice

The phone line is experimental. It uses Vapi's custom LLM format.

- `POST /chat/completions` needs `VAPI_SECRET`, checked before the body is read. With no secret configured every request is 401.
- It uses the same chat service with a voice prompt, a 400-token cap and no `read_file`. Greetings and one-word replies skip the search. Spoken emails are normalised by rules, with a call to the `small` model alias when the rules cannot repair one.
- Each piece is sent as the model writes it, without markdown. `VOICE_TURN_DEADLINE_S` (20 s) bounds a turn: if nothing was said by then, a short spoken line is sent. Nothing is spoken twice.
- Bad input, model errors and gateway limits get a short spoken line with HTTP 200, so the call does not drop. When the caller interrupts, Vapi stops the speech and sends a new request.

## Data

- **Qdrant**, collection `diablo_index_v2`: named vectors `dense` (384) and `sparse` (BM25). Each item has repo, path, sha, lines, kind, origin and text; file cards also have language, size, symbols, dependencies and the text of the file. That text is not embedded, and search results leave it out.
- **Postgres**: `repos` (rules and what is indexed), `webhook_events` (delivery ids, 30 days), `index_jobs`, `traces` (30 days).
- **Files**: `backend/repos.yaml` (the repo list), `backend/data/` (my notes), `backend/eval/` (questions, pinned corpus, thresholds, results).

## When a part fails

| Down | What happens |
|---|---|
| Gateway | With `HF_TOKEN` set, a direct call to the Hugging Face router, capped per minute. Without it: no first token in time gives `model_busy` with a time to retry; a refused connection or a 5xx gives `model_unavailable`. On the server the direct call is off |
| Postgres | Chat still answers. No traces, the webhook returns 500, status fields are null, `/ready` fails. A delivery lost this way is picked up by the next push or the hourly check |
| Qdrant | Answers go on without retrieved context, so live and calendar questions still work. `/ready` fails |
| GitHub | Index jobs retry with growing pauses, and a rate limit waits until its reset time. Code questions use the text kept in the index |
| A coding site | That site shows as unavailable, the others still answer, and the reply says it could not be fetched |
| Cal.com | The calendar routes return 502 and the error body stays in the log. Without a key, 503 "Booking is unavailable right now." |
| Index worker | Its job goes back to the queue. Chat goes on with the old index |

## Where it runs

One free Oracle Cloud VM (arm64, 2 cores, 12 GB) runs both of my services with Docker Compose, as two Compose projects. The gateway project (`/srv/gateway`) has the gateway, its databases, Caddy and the monitoring. The Diablo project (`/srv/diablo`) has the app, Postgres and Qdrant. One Caddy serves both host names over HTTPS.

```mermaid
flowchart LR
  U["Visitors"] -->|"HTTPS 443"| C
  subgraph VM["Oracle Cloud VM, Docker Compose"]
    subgraph G["gateway project"]
      C["Caddy"] -->|"gateway host, and caddy:8081<br/>for Diablo"| GW["gateway"]
      GW --> S1[("Postgres, Redis")]
      M["Prometheus, Grafana,<br/>Loki, Alloy"]
    end
    subgraph D["diablo project"]
      DB["diablo app"] --> PG2[("Postgres")]
      DB --> Q[("Qdrant")]
    end
    C -->|"diablo host"| DB
    DB -->|"model calls to caddy:8081"| C
    M -.->|"metrics and logs"| DB
  end
  GW -->|"HTTPS"| HF["Hugging Face router"]
```

- **Request path.** Visitor, Caddy, Diablo, `caddy:8081`, gateway, Hugging Face router. Diablo reaches the gateway through a second Caddy listener that publishes no host port. That way the gateway only sees an `X-Forwarded-For` header that Caddy wrote, not one a container made up.
- **Networks.** `edge` has Caddy and the Diablo app only. `monitor` has Prometheus and the Diablo app only, so Prometheus can scrape `diablo:8200`. `backend` is internal to this project (app, Postgres, Qdrant). The Diablo project publishes no host port.
- **Ports.** Only 22, 80 and 443 answer from outside. `/metrics` answers 404 on both public host names.
