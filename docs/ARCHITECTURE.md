# Architecture

How the app works, and where it runs. The first part is the app; "Where it runs" at the end is the VM, the networks and the request path. How a commit gets there is in [DEPLOYMENT.md](DEPLOYMENT.md).

## Picture

```mermaid
flowchart LR
  V[Visitor browser] -->|POST /v1/chat/stream SSE| API
  C[Caller via Vapi] -->|POST /chat/completions| API
  GH[GitHub] -->|signed push webhook| API

  subgraph API[FastAPI container]
    R[routes] --> S[services]
    S --> RET[retriever]
    S --> CR[code reader]
    S --> LT[live router and live tools]
    S --> LLM[llm client]
    S --> CAL[Cal.com tools]
    W[index worker loop]
  end

  RET --> Q[(Qdrant: dense + sparse)]
  CR -->|file at the indexed commit| RAW[raw.githubusercontent.com]
  LT -->|profiles, submissions, cached| CP[Codeforces, LeetCode, AtCoder, CodeChef]
  LT -->|repos, commits, cached| GH
  W --> Q
  W -->|head, compare, trees, files, repo list| GH
  API --> PG[(Postgres: repos, webhook_events, index_jobs, traces)]
  W --> PG
  LLM -->|main / small aliases| GW[Gateway]
  LLM -.->|gateway down, HF_TOKEN set| HF[HF router direct]
  CAL --> CC[Cal.com]
```

## Layers

- `src/api/` holds the routes. They parse the request (Pydantic models in `src/schemas.py` and `src/api/schemas.py`) and shape the response. Chat, webhook, admin and status routes call a service. The calendar routes call the calendar tool directly, `/ready` checks Qdrant and Postgres itself, and the voice route runs its own streaming loop around the chat service. Messages the visitor sees are in `errors.py`.
- `src/services/` holds the logic: `chat_service` (guardrails, retrieval, model turns, tools, answer), `booking`, `webhook_service`, `admin_service`, `status_service`, `live_service`, `trace_service`.
- Below that: `retrieval/` (`retriever.py`, `query.py` for follow-ups, `code_reader.py`, `citations.py`), `vectordb/vector_store.py`, `llm/` (`llm_client.py`, `reply_stream.py`, `output_parser.py`), `indexing/` (`github.py`, `cards.py`, `chunker.py`, `indexer.py`, `worker.py`), `db/*.py` (plain SQL), `tools/` (`tool_executor.py`, `calendar_tools.py`, `cp_tools.py`, `github_tools.py`, `live_common.py`, `live_router.py`).
- Inside `src/`, `config.py` is the only place that reads the environment and `config.yaml`. The scripts in `backend/scripts/` read their own variables.

The frontend has the same idea: `pages/` (chat, status), `components/`, `hooks/` (`useChatStream`, `useStatusReport`, `useLive`, `useReadiness`, `useIndexStatus`, `useCalendar`, `useCopy`, `useDocumentTitle`, `useFetched`), `lib/` for pure code (the SSE parser, the chat message model and how each stream event changes a message, keeping the chat in `sessionStorage`, validation of the server's payloads), and `api/` as the only code that calls `fetch`. `useChatStream` only does IO, abort and session handling; what each event does to the message is in `lib/chatMessage.ts`, which is unit tested on its own. The look is described in [chat-ui/README.md](../chat-ui/README.md).

## What is in the index

Everything searched is prose. There are no code chunks. The text of a source file is kept in the payload of its file card (`source`), only to be shown to the model: it is not embedded, and search results leave it out.

| kind | what | how it is split |
|---|---|---|
| `profile` | My knowledge files in `backend/data/` (`resume.md`, `highlights.md`, `contact.md`; stable facts only, live numbers come from the tools) | By headings, then paragraphs, up to 1000 characters with 200 overlap |
| `doc` | `.md` and `.mdx` files of each repo | The same way |
| `file_card` | One per other indexed file (code, config, text): repo, path, language, line count, size, the top-level names a per-language regex finds, and dependencies for `requirements*.txt`, `pyproject.toml`, `package.json` and `pom.xml` | One item per file. The card describes the file; it does not hold its content |
| `repo_card` | One per repo: fork or not, description, languages, dependencies, top-level folders and files, notable files, created date, last commit date and sha | Rebuilt after every index of the repo |

The text that is embedded is the short repo name, the path and the text, so a question that names a repo or a file finds it. Every item has an `origin`: `own` or `third_party`. A fork is third party unless `repos.yaml` says `own_work: true`, and paths under `third_party_paths` are third party (the persona prompt files in Persona-Ai, the cloned pages in WebCloner). A repo card is always `own`, so a fork can still be found through its card.

## A web question, step by step

1. `POST /v1/chat/stream` checks the body and sends `meta` with the request id, then `status: retrieving`.
2. A regex list on the input catches common prompt injection, off-topic phrasing and private matters (pay, age, religion and the like) before any model call, and answers with a fixed sentence. It is a list of patterns, not a classifier, and it is not complete. Only the message itself can be refused. The history comes from the client: a user turn the same checks would refuse is left out of what the model sees, together with the replies after it, and an assistant turn that tries to change the rules is left out.
3. A short or pronoun follow-up ("and its tests?") is rewritten before search: `retrieval/query.py` puts the repo the conversation was about and the last two questions in front of it. No model call.
4. The retriever embeds the query twice (bge-small dense, BM25 sparse), runs both searches with exact dense search, and fuses them with RRF. The filter keeps items that are my own work, plus items of any repo the question names. The top 6 are kept. If none of the 6 is from my notes in `backend/data/`, my best note takes the last place, because repo files often outrank the notes even for a question only the notes answer. A message with three to six questions is searched one question at a time and the results are merged, up to 8 chunks; with more than six it is one search over the whole message. In parallel, `live_router` checks whether the question asks about live ratings, submissions or recent GitHub work and runs the matching live tool so its result goes first in `<context>` as `LIVE DATA`.
5. Unless the top item is a profile chunk, the code reader takes the first two file cards in the results (when there are fewer than two, it adds file cards from the repo most of the results come from, ranked by the words of the question), reads each file at the indexed commit, and swaps the card for an 80-line window. The window starts at a symbol the question names, or else where the most question words appear.
6. The model call streams through the gateway. The system message is fixed per channel and per booking on or off. The date, the `<context>` block and the question go in the last user message, so the model server can reuse the cached system prompt. `ReplyStream` sends text to the browser as `token` events. If the model writes a line starting `TOOL: {json}`, that line is held back and never shown.
7. A tool line is parsed and checked. `read_file`, `check_availability`, or one of the live tools (`get_cp_profiles`, `list_my_repos`, `get_repo_activity`) runs, its result is added, and the model answers once more. That is at most two model calls. On the web, a plain request to book a call and a message that only asks whether a time or a day is free ("Is 4 pm free tomorrow?") never reach the model: the server looks the day up and answers from the calendar. A model reply that says a time is free when no lookup ran in that turn is replaced by a request to pick a day. `book_meeting` books only when the previous assistant message was the exact confirmation for that slot and email, the server's own in-memory record says it asked this visitor for that confirmation in the last 15 minutes, and the visitor's message is a plain yes; otherwise Diablo asks for that confirmation.
8. `sources` lists each item's repo, path, sha, lines, url, score, kind and origin. It is not everything the model was given: I show the chunks of each repo that the answer or the question names, or whose file the answer names, and for a follow-up I also count the questions just before it. I show a chunk of my notes only when no repo row is shown or when the answer uses words found only in that chunk (`backing` in `retrieval/citations.py`). It is empty unless the reply is an answer. `done` carries the final text (the same as the streamed tokens), `kind` (`answer`, `private`, `not_covered` or `off_topic`), any booking widget data, `truncated` and timings.
9. A trace with timings, sources and tool calls is saved in the background.

## Voice

- `POST /chat/completions` takes Vapi's custom LLM request (OpenAI format). It needs `VAPI_SECRET` as `Authorization: Bearer` or as `X-Vapi-Secret`; with no secret configured every request is 401. `backend/scripts/vapi_setup.py` creates or updates the assistant with `model.url` set to `PUBLIC_URL`, the secret in `model.headers` as `X-Vapi-Secret`, recording off, and no server URL, prompt or tools on Vapi's side.
- It uses the same chat service with the voice prompt, a 400-token cap and no `read_file`. Greetings and one-word replies skip retrieval. Spoken emails are normalised by `utils/email_normalizer.py`, with a call to the `small` model alias when the rules cannot repair one. Spoken "john at company dot c o m" is still not repaired; it is the one strict xfail in the tests.
- Streaming sends each piece as the model writes it, with markdown markers removed per piece. `VOICE_TURN_DEADLINE_S` (20 s) bounds a turn: if nothing was said by then, a short spoken line is sent; if something was said, the stream ends. A turn that calls a tool waits until the tool is done. Nothing is spoken twice.
- Bad or oversized input gets a short spoken line with HTTP 200, never a 500, so the call does not drop. Model errors and gateway limits are spoken too.
- Barge-in is handled by Vapi: it stops the speech and sends a new request. The backend never blocks overlapping requests from one call.
- The Vapi assistant was created with `backend/scripts/vapi_setup.py` and attached to the phone number. I have not made a real phone call or a Vapi web call. The endpoint is tested with requests shaped like Vapi's, and on the live site with a request I sent by hand: 401 without the secret, 401 with a wrong one, a streamed answer with the right one. What Vapi's docs say and what they leave open is in [DECISIONS.md](DECISIONS.md).

## A push, step by step

Webhooks are registered on every indexed repo since 2026-12-17, from my machine with `backend/scripts/register_webhooks.py`. New repos are found by an hourly poll ([TOOLS_AND_INDEXING.md](TOOLS_AND_INDEXING.md)).

1. GitHub sends a push. The webhook reads at most 5 MB of body, checks `X-Hub-Signature-256`, stores the delivery id (a repeat returns `duplicate`), ignores other branches, deleted branches and unknown or disabled repos, and queues a job. If a job for that repo is already queued it answers `already_queued` and adds nothing.
2. The worker claims the oldest runnable job and marks the other queued jobs of that repo done, because one run to the head covers them all.
3. The push is only a hint. The worker asks GitHub for the head of the default branch and indexes to that. It compares the last indexed sha with the head. If the compare is not "ahead" (a force push or diverged history), lists 300 or more files, or is a 404, the repo gets a full index. A full job, a repo never indexed, and a retry after a failed attempt also get a full index.
4. For each changed file, up to 8 at a time: a changed README or doc is split again, a changed or added source file gets a new card, and a removed file loses its items. Renames are a delete plus an add. Then the repo card is rebuilt. Code itself is current because it is read at the new sha when someone asks.
5. The repo row gets the new sha and time. The job records counts and how long it took from queued to done, which feeds `push_to_searchable_s` on the status page.

GitHub does not redeliver a failed webhook on its own, and personal accounts have no event for a new repo. At start-up and every hour (`REPO_DISCOVERY_EVERY_S`, default 3600 s), the worker lists my public repos to add any new non-fork, non-archived repo created after `DISCOVER_REPOS_SINCE`, and queues a `sweep` job for each indexed repo pushed after it was indexed or never indexed. A file dropped by the secrets filter logs one line and counts in `diablo_index_secret_skips_total`.

## Data

- **Qdrant**, collection `diablo_index_v2` (`config.yaml`, or `QDRANT_COLLECTION`): named vectors `dense` (384) and `sparse` (BM25). Payload: repo, path, sha, blob_sha, chunk_index, start and end line, kind, origin, text; file cards also have language, lines, size, symbols and dependencies. Indexed payload fields: repo, path, kind, origin.
- **Postgres**: `repos` (rules and what is indexed), `webhook_events` (delivery ids, 30 days), `index_jobs` (kind `push`, `full` or `sweep`), `traces` (30 days).
- **Files**: `backend/repos.yaml` (the repo list for `rebuild`), `backend/data/` (knowledge files), `backend/eval/` (golden set, pinned corpus, thresholds, results).

## What fails how

| Down | What happens |
|---|---|
| Gateway | With `HF_TOKEN`, a direct call to the HF router, capped per minute (with `GATEWAY_URL` set empty, every call goes that way). Without it: no first token in time gives `model_busy` with a time to retry; a refused connection or 5xx gives `model_unavailable`. |
| Postgres | Chat still answers. No traces, the webhook returns 500, status fields are null, `/ready` fails. A delivery lost this way is picked up by the next push or the hourly sweep. |
| Qdrant | `/ready` fails. Answers go on with no retrieved context, so calendar and general questions still work and code questions get no sources. |
| GitHub | Index jobs retry with backoff; a rate limit waits until its reset time. A live code read gives up after 3 s and the answer uses the card. |
| Cal.com | The calendar routes return 502 and the error body stays in the log; without a key, 503 "Booking is unavailable right now." |

## Where it runs

One Oracle Cloud Always Free VM (VM.Standard.A1.Flex, arm64, Ubuntu 24.04) runs both of my services with Docker Compose, as two Compose projects. The gateway project (`/srv/gateway`) has the gateway, its Postgres and Redis, Caddy, Prometheus and Grafana. The Diablo project (`/srv/diablo`) has the Diablo app, its Postgres and Qdrant. One Caddy, from the gateway project, serves both public host names with Let's Encrypt certificates: https://gateway-raghav.duckdns.org and https://diablo-raghav.duckdns.org.

```mermaid
flowchart LR
  U[Visitors] -->|HTTPS 443| C
  subgraph VM[Oracle Cloud VM, arm64, Docker Compose]
    C[Caddy, gateway project]
    subgraph G[gateway project]
      GW[gateway] --> PG1[(Postgres)]
      GW --> R[(Redis)]
      P[Prometheus] --> GF[Grafana]
    end
    subgraph D[diablo project]
      DB[diablo app] --> PG2[(Postgres)]
      DB --> Q[(Qdrant)]
    end
    C -->|gateway host| GW
    C -->|diablo host| DB
    DB -->|caddy:8081| C
    P -.->|scrape| GW
    P -.->|monitor network| DB
  end
  GW -->|HTTPS| HF[Hugging Face router]
```

- **Request path.** Visitor, then Caddy, then the Diablo app, then `caddy:8081`, then the gateway, then the Hugging Face router. Diablo does not call the gateway directly. The gateway is not on the `edge` network; Diablo reaches it through a second Caddy listener, `caddy:8081`, which publishes no host port. That way the gateway only sees Caddy's address and the `X-Forwarded-For` header that Caddy writes (`TRUST_X_FORWARDED_FOR` is forced on in the gateway's prod file), not one a container made up.
- **Networks.** `edge` has Caddy and the Diablo app only. `monitor` has Prometheus and the Diablo app only, so Prometheus can scrape `diablo:8200`. `backend` is internal to the Diablo project (app, Postgres, Qdrant; it is declared `internal: true` in `docker-compose.prod.yml`). The Diablo project publishes no host port.
- **Ports.** Only 22, 80 and 443 answer from outside. I checked from outside that 3001, 9090, 5432, 6379, 6333, 8100 and 8200 are closed. `/metrics` answers 404 on both public host names; Prometheus reads it over the `monitor` network with its own token.
- **Models.** Only the Hugging Face router is a provider on the VM (`providers.prod.yaml` in the gateway repo). Sasta Ollama runs only on my Mac and is not deployed. Diablo's own Hugging Face fallback is off on the VM, so if the gateway is down the chat answers `model_unavailable`.

The deploy side (image, ssh key, rollback) is in [DEPLOYMENT.md](DEPLOYMENT.md). Metrics, backups and what to do when something fails are in [OPERATIONS.md](OPERATIONS.md).
