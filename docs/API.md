# API

All bodies are JSON, at most 1 MB (the GitHub webhook 5 MB). A larger body gets 413 before it is parsed.

- **Validation.** Unknown fields are rejected with 422 (the voice endpoint ignores them instead). A 422 body is `{"detail": [{"loc", "msg", "type"}]}` with no copy of the input.
- **Try it in the browser.** `/docs` lists all routes, the admin ones too. They still need the key.
- **Request id.** Every response has an `X-Request-Id` header. The server makes the id (`req_` and 16 hex characters). An id sent by the caller is only written to the log as `client_request_id`.

## Chat

### `POST /v1/chat/stream`

The web chat, as server-sent events. It is the only chat endpoint, and the job match below uses the same kind of stream.

Request:

```json
{"message": "How does the HTTP server pick a worker thread?", "history": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello"}]}
```

- `message` has 1 to 2000 characters.
- `history` has at most 20 turns, with the roles `user` and `assistant` only. A user turn has up to 2000 characters, an assistant turn up to 12000.
- The channel is always web here. Visitor text is not HTML-stripped; the UI renders markdown without raw HTML.

The history comes from the client, so nothing in it is trusted:

- A user turn that the guardrails would refuse is left out of what the model sees, together with the replies after it, whatever they say.
- An assistant turn that tries to change the rules is left out.
- Only the message itself can get a request refused, never the history.

The API serves no CORS headers unless `ALLOWED_ORIGINS` lists the site. For a listed origin it allows GET and POST with a `Content-Type` header, no credentials, and exposes `X-Request-Id` and `Retry-After`.

While an answer is being worked on, a comment line (`: still working`) is sent every 10 seconds without an event. The chat page gives up after 35 seconds without a byte and offers a retry.

Events, in order ([with the calls behind them](ARCHITECTURE.md#a-web-question-step-by-step)):

| event | data |
|---|---|
| `meta` | `{"request_id": "req_..."}` |
| `status` | `{"stage": "retrieving"}`, then `{"stage": "writing"}` |
| `token` | `{"text": "..."}`, many times |
| `sources` | list of `{repo, path, sha, start_line, end_line, url, score, kind, origin}` |
| `done` | `{response, kind, ui, booking_confirmed, booking_details, truncated, tools, searched_repos, latency_ms}` |
| `error` | `{code, message, retryable, retry_after}`, plus `reason` on `rate_limited` |

#### `sources`

- `kind` is `profile`, `doc`, `file_card`, `repo_card` or `code` (a window of the real file).
- `origin` is `own` or `third_party`.
- `url` points at the file and lines on GitHub at that commit. For a repo card it is the repo page.

Which chunks are listed:

- The chunks of every repo that the answer or the question names (in any case, or by a shorter form such as "HTTP server"), or whose file the answer names (`server.py`). For a follow-up the questions just before it count too, so "does it ..." keeps the repo it is about.
- A chunk of his notes only when no repo row is listed, or when the answer uses words found only in that chunk.
- Everything when that would leave nothing, unless a live tool answered.
- Nothing unless `done.kind` is `answer`.

#### `done`

| Field | What it holds |
|---|---|
| `response` | The final text |
| `kind` | What the reply is: `answer`, `private`, `not_covered` or `off_topic` |
| `ui` | What the page should show under the reply, or `null` |
| `booking_confirmed` | `true` after a booking was made |
| `booking_details` | Then `{booking_id, date, time, email, meet_url}`, else `null` |
| `truncated` | `true` when the model hit its token cap |
| `tools` | Names of the tools that ran for this answer, in order, or an empty list |
| `searched_repos` | How many repos the search looked in, or `null` when there was no search or it found nothing |
| `latency_ms` | `{retrieve, first_token, total}`, plus the parts listed under `/v1/trace` for the steps that ran |

`response` equals the streamed tokens joined, for guardrail replies too, with two exceptions. A streamed reply that says a time is free although no lookup ran is replaced by a request to pick a day. And text the model wrote before a booking tool line is streamed but not kept, so `response` holds only the server's own sentence.

The kinds:

- `answer`: an answer, including one that says which detail his notes leave out.
- `private`: the refusal for private matters, sent without calling the model, or the model's own reply with that sentence. Private matters are pay, age, religion, politics, health, relationship status, exact address, gender, orientation, nationality and family contact details.
- `not_covered`: the reply is the not-covered sentence ("I don't have that detail."), alone or followed only by the next step ("You could ask him directly."). One sentence from the model that only says it has nothing on the question counts too. A reply that gives facts and then names what is missing is an `answer`.
- `off_topic`: the guardrail reply to an off-topic request or an attempt to change the rules, sent without calling the model.

The values of `ui`:

- `{"type": "calendar"}`: the booking form, for the visitor to pick a day.
- `{"type": "confirm"}`: the reply asks for a yes before it books.
- `{"type": "booking", "date", "slots"}`: the slots come only from a `check_availability` result.

Latency is measured on the server from the request. `first_token` is `null` when the model was not called.

#### `error`

| Code | When |
|---|---|
| `rate_limited` | The gateway answered 429 |
| `model_busy` | The first token did not arrive in time while the gateway is up and there is no direct fallback |
| `model_unavailable` | The gateway or the model is down, or no model call was allowed |
| `internal` | Anything else |

- `rate_limited`: `retry_after` is in seconds, and `reason` is `rate_limit_exceeded`, `user_rate_limit_exceeded` or `budget_exceeded`. A spent budget is `retryable: false`.
- `model_busy`: the message says when to retry (`MODEL_BUSY_RETRY_AFTER_S`, default 20).
- `model_unavailable` also covers a request the gateway rejected, a direct fallback over its per-minute cap, and `GATEWAY_URL` and `HF_TOKEN` both empty.

The branches that lead to each code are drawn in [DECISIONS.md](DECISIONS.md#model-calls-gateway-first-direct-fallback).

## Job match

### `POST /v1/match/stream`

Checks a pasted job description against his files ([the steps](ARCHITECTURE.md#a-job-description-step-by-step)). The request is `{"text": "..."}` with 1 to 8000 characters, anything else is 422. The answer is a stream like the one of the chat, with the same comment line every 10 seconds.

| event | data |
|---|---|
| `meta` | `{"request_id": "req_..."}` |
| `status` | `{"stage": "reading"}`, then `{"stage": "searching"}` and `{"stage": "checking"}` when there is something to check |
| `done` | `{message, points, ask, searched_repos, latency_ms}` |
| `error` | As in the chat, with three more codes below |

| Field of `done` | What it holds |
|---|---|
| `points` | Up to 8 of `{point, verdict, reason, sources}` |
| `ask` | Up to 5 points that files cannot show, such as years of experience |
| `message` | A sentence when nothing was checked, because the text does not read like a job description, else `null` |
| `searched_repos` | How many repos the search looked in, or `null` when nothing was checked |
| `latency_ms` | `{read, retrieve, check, total}`, without the steps that did not run |

- `verdict` is `backed`, `partly` or `none`. The first two always come with at least one source.
- `sources` has the rows that the chat has, best first. It is empty for `none`.
- `reason` is one sentence of plain text, at most 160 characters.

| Code | When |
|---|---|
| `timeout` | The match took more than 60 seconds |
| `bad_reply` | The model did not send usable JSON, and neither did the one retry |
| `search_unavailable` | Qdrant is down or the index is empty |

All three are `retryable`. The limits of the gateway count here too, with the same `rate_limited` event.

## Voice

### `POST /chat/completions`

Vapi's custom LLM endpoint, OpenAI chat completion format.

- **Auth.** `Authorization: Bearer <VAPI_SECRET>` or `X-Vapi-Secret: <VAPI_SECRET>`, checked before the body is read. Without a match, 401 `{"detail": "Unauthorized"}`, whatever the body. With no `VAPI_SECRET` configured, every request is 401.
- **Request.** `{"messages": [...], "stream": true|false, "call": {"id": "..."}}`. Other fields are ignored. `call.id` is used as the visitor id when it is a non-empty string; otherwise the client address is.
- **Response.** An OpenAI `chat.completion` object. When `stream` is true, `chat.completion.chunk` SSE frames (a role chunk, content chunks, a stop chunk) ending with `data: [DONE]`. No sources.

Problems are spoken, with status 200. Each of these gets a short spoken line:

- a body that is not a JSON object, or an empty or unreadable message list
- a slow or busy model, or a model outage
- a gateway 429 ("I am getting too many requests, please try again in N seconds.")
- an internal error

Overlong messages are cut to the chat limits.

## Booking

| Route | What it does |
|---|---|
| `GET /v1/availability?date=YYYY-MM-DD` | `{date, available_slots, count}` for a day |
| `GET /v1/calendar/slots?date=YYYY-MM-DD` | `{slots}`, the shape the calendar widget uses |

- **Time zone.** Booking is pinned to IST (Asia/Kolkata): the routes take a date only and every time is IST.
- **Dates.** A date must be from today up to 60 days ahead, otherwise 400 `Pick a date from today up to 60 days ahead.`. A malformed date is 400 too.
- **Not configured.** Without `CAL_API_KEY` and a numeric `CAL_EVENT_TYPE_ID`, both routes return 503 `{"detail": "Booking is unavailable right now."}`.
- **Cal.com errors.** They return 502 with a plain message. The start of Cal.com's own error body goes to the log, with email addresses removed, never to the caller.
- **Cache.** Slots are cached for 60 seconds, and lookups of the same day at the same time share one Cal.com call.

Booking itself happens in chat after the visitor confirms. The model asks for the tool both times, but the server decides. The first time it only writes down what it asked, and the second time it checks that record before it calls Cal.com.

```mermaid
sequenceDiagram
  participant V as Visitor
  participant D as Diablo
  participant M as Model
  participant C as Cal.com
  V->>D: a slot, a name and an email
  D->>M: message and context
  M-->>D: TOOL line, book_meeting
  Note over D: keep a hash of the question<br/>for 15 minutes, book nothing
  D-->>V: Please confirm these details
  V->>D: Yes, book it
  D->>M: message and context
  M-->>D: TOOL line, book_meeting
  alt record found and a plain yes
    Note over D: delete the record
    D->>C: POST /bookings
    C-->>D: booked, slot taken or an error
    D-->>V: confirmation, other times or the reason
  else anything missing
    D-->>V: the same question again
  end
```

- **What has to match.** The previous assistant turn is Diablo's confirmation for exactly that slot, name and email. The server itself asked this visitor (the same hashed visitor id) to confirm those details in the last 15 minutes.
- **A day that cannot be booked.** A day that is past, more than 60 days ahead or not in the calendar gets a request to pick another day, and no question to confirm.
- **An unclear answer from Cal.com.** Without a booking id in it, the visitor is told that the booking may or may not exist.
- **A faked history.** A confirmation written into the history by the client is asked again instead.
- **What is kept.** Only a hash of the visitor id and the details, in memory. After a restart the visitor is asked once more.
- **Changes.** Cancelling or moving a booking is not done in chat or voice. The visitor uses the links in the Cal.com confirmation email.

## Push to index

### `POST /webhooks/github`

GitHub push webhook. Content type `application/json`.

| Case | Status | Body |
|---|---|---|
| Body over 5 MB | 413 | `{"detail": "Payload too large"}` |
| Missing or wrong `X-Hub-Signature-256` (or no `GITHUB_WEBHOOK_SECRET` set) | 401 | `{"detail": "Invalid signature"}` |
| `ping` or another event | 200 | `{"queued": false, "reason": "ignored"}` |
| Push without `X-GitHub-Delivery` | 400 | `{"detail": "Missing X-GitHub-Delivery"}` |
| Push payload that cannot be read | 400 | `{"detail": "Unreadable push payload"}` |
| Same `X-GitHub-Delivery` again | 200 | `{"queued": false, "reason": "duplicate"}` |
| Unknown or disabled repo, other branch, branch deleted | 200 | `{"queued": false, "reason": "ignored"}` |
| A job for the repo is already queued | 200 | `{"queued": false, "reason": "already_queued"}` |
| Push to the default branch of a known repo | 200 | `{"queued": true, "job_id": 12}` |
| Database down | 500 | `{"detail": "Could not store the event"}` |

A redelivery of a stored delivery id is a `duplicate`, so to recover a failed job use `POST /admin/jobs/{id}/retry`.

A missed delivery is caught by the next push or by the hourly sweep ([TOOLS_AND_INDEXING.md](TOOLS_AND_INDEXING.md#a-push-step-by-step)).

## Status and traces

### `GET /v1/status`

Public. Fields that have no data yet are `null`. The whole response is cached for 30 seconds, and requests that arrive while it is being built wait for that one build.

```text
{
  "version": "<commit or dev>",
  "index": {"repos": <repos in Qdrant>, "last_indexed_at": null, "push_to_searchable_s": {"p50": null, "p95": null, "n": 0}},
  "eval": {"git_sha": "...", "git_dirty": false, "run_at": "...", "k": <top_k>, "holdout_n": <n>, "holdout_hit_rate": <0..1>, "holdout_mrr": <0..1>, "code_read_n": <n>, "code_read_hit_rate": <0..1>},
  "latency_ms": {"first_token": {"p50": null, "p95": null}, "total": {"p50": null, "p95": null}, "n": 0},
  "providers": {
    "gateway": {"url_configured": true, "state": "up", "providers": [{"name": "mock", "healthy": true, "last_seen": null}]},
    "fallbacks_24h": <n>,
    "errors_24h": {"model_unavailable": <n>, "model_busy": <n>, "rate_limited": <n>}
  },
  "features": {"booking": false, "voice": true, "voice_number": "<number>"},
  "usage": {"answers_24h": <n>, "answers_7d": <n>, "answers_total": <n>},
  "history": {"kept_days": 30, "answers_by_day": [{"day": "2026-12-26", "answers": <n>}], "answers_by_second": [<n>, ...]},
  "tools": {"calls_7d": <n>, "ok_7d": <n>, "success_rate_7d": <0..1>, "by_tool": [{"name": "get_cp_profiles", "calls": <n>, "ok": <n>}]},
  "answer_eval": {"right": <n>, "n": <n>, "groups": {"right_tool": {"right": <n>, "n": <n>}, ...}, "lookup_only": <n>, "run_at": "...", "server_version": "..."},
  "match_eval": null,
  "webhooks": {"enabled": false, "last_received_at": null, "received_7d": <n>}
}
```

- `index.repos` counts the repos in the vector index, so it is filled after `index-corpus` too. `last_indexed_at` and `push_to_searchable_s` come from Postgres.
  - `index-corpus` writes no repo row, so `last_indexed_at` stays empty until the worker, `index-repo` or `record-indexed` has written one.
  - `push_to_searchable_s` stays empty until a push job has run.
- `eval` is read from `backend/eval/results/latest.json`, or `null` if that file is missing or has another shape.
- `latency_ms` covers answers without an error in the last 24 hours; first token is web only.
- `providers.gateway.state` is `up`, `down`, `unknown`, or `off` when `GATEWAY_URL` is set empty. It is read from the gateway's `/v1/status` when the status is built.
  - `providers` is that endpoint's list of `name`, `healthy` and `last_seen`, or `null`.
  - `fallbacks_24h` counts answers that used the direct provider.
  - `errors_24h` counts failed chats in the last 24 hours by code.
- `features.voice` is true when `VAPI_SECRET` is set, `features.voice_number` appears only when `VOICE_NUMBER` is set, and `features.booking` is true when `CAL_API_KEY` is set and `CAL_EVENT_TYPE_ID` is a number.
- `usage` counts answered chats without an error in Postgres for the last 24 hours, the last 7 days, and all stored traces.
- `history` is what the two charts on the metrics page draw.
  - `answers_by_day` has the last 14 UTC days, oldest first, with 0 for a day without answers.
  - `answers_by_second` has 11 numbers: answers that took 0 to 1 s, 1 to 2 s, up to 9 to 10 s, and 10 s or more.
  - `kept_days` is how long traces are stored, so `usage.answers_total` covers at most that long.
- `features.live_metrics_url` appears only when `LIVE_METRICS_URL` is set.
- There is no field for the visitor rate limit. The gateway enforces it and does not say its size in any reply: `X-RateLimit-Remaining-Requests` is what is left for the whole key.
- `tools` counts tool calls from traces in the last 7 days, total and per tool (`by_tool`, ordered by calls descending). `success_rate_7d` is `null` when `calls_7d` is 0.
- `answer_eval` is the [answer test on the live site](TESTING.md#tools-and-answers-196-questions), read from `backend/eval/results/cases_holdout.json`. `lookup_only` counts the misses whose answer was right, but which ran a live lookup that was not needed.
- `match_eval` has the same shape and is the [test of the job match](TESTING.md#job-match), read from `backend/eval/results/match.json`. Either is `null` when its file is missing or has another shape.
- `webhooks.enabled` is true when `GITHUB_WEBHOOK_SECRET` is set. `last_received_at` and `received_7d` come from stored webhook deliveries in Postgres.

### `GET /v1/live`

Public. Live competitive programming profiles (Codeforces, LeetCode, AtCoder, CodeChef) and a GitHub summary for the configured handles. It reads through the live tools' in-memory caches (10 minutes per coding site, 5 minutes for GitHub, 1 minute after a failed fetch), and concurrent requests share one upstream fetch.

```text
{
  "fetched_at": "...",
  "cp": [
    {
      "site": "codeforces",
      "label": "Codeforces",
      "handle": "...",
      "url": "https://codeforces.com/profile/...",
      "ok": true,
      "rating": <n>,
      "max_rating": <n>,
      "rank": "...",
      "solved": null,
      "contests": <n>,
      "recent": [{"problem": "...", "verdict": "Accepted", "lang": "...", "at": "..."}],
      "fetched_at": "..."
    }
  ],
  "github": {
    "public_repos": <n>,
    "latest_push": {"repo": "...", "url": "https://github.com/...", "pushed_at": "..."}
  }
}
```

This shows the shape, not a live fetch.

- `cp` has one entry each for `codeforces`, `leetcode`, `atcoder` and `codechef`. When a site cannot be read, its entry has `ok: false`, `null` stats and an empty `recent` list; the route still returns 200. `recent` holds up to 5 recent submissions.
- `github.public_repos` counts all public repositories of `GITHUB_OWNER` (up to 100 from one API call), and `latest_push` is the most recently pushed non-fork repository. Both are `null` when GitHub cannot be read.

### `GET /v1/index/status`

For each enabled repo `full_name, indexed_sha, indexed_at, status` from Postgres (the error text of a failed job is only on `/admin/jobs`), job counts (`queued`, `running`, `failed`), and `chunks`, the number of points in Qdrant.

### `GET /v1/trace/{request_id}`

404 if unknown, 503 if the database is down. No message text is stored.

| Field | What it holds |
|---|---|
| `request_id`, `channel`, `created_at` | Which answer it is. The channel is `web`, `voice` or `match` |
| `stages` | Milliseconds of `guardrails`, `retrieve`, `model` and `tools` |
| `parts` | Pieces of those stages, as `{name, ms, part_of}` |
| `first_token_ms`, `total_ms` | Times from the request |
| `chunks` | Every chunk the model was given, in that order |
| `provider`, `fallback` | Who answered, and whether it was the direct fallback |
| `tools` | Each tool call as `{name, ok, ms}` |

- **A job match** has the stages `read`, `retrieve` and `check`, no first token, and in `chunks` the passages of all points.
- **Parts of `retrieve`:** `search` and `read_code`.
- **Parts of `model`:** `model_wait` runs from the first model call to the first piece of its stream, and `thinking` from there to its first text.
- **Chunks** have `rank`, `score`, `kind` and `used`, which is true when the chunk is listed as a source under the answer. A trace from before 2026-12-27 holds only the listed ones and has no `kind` or `used`.
- **Tools** have `routed: true` when the server ran the tool before the model call.

## Health

| Route | Meaning |
|---|---|
| `GET /health` | The process is up |
| `GET /ready` | Qdrant has the collection with at least one point and Postgres answers; 503 otherwise |
| `GET /metrics` | Prometheus text, with a key. The metric list is in [OPERATIONS.md](OPERATIONS.md#metrics) |

The body of `/ready` has `ready`, `checks` (`qdrant`, `postgres`, `chunks`) and `features` (`booking`, `model_direct_fallback`; `booking` as on the status page).

`/metrics` takes one of these:

- the admin key, as `X-Admin-Key` or as `Authorization: Bearer <ADMIN_KEY>`
- `Authorization: Bearer <METRICS_TOKEN>`, which is what Prometheus sends. This token opens only this route.

It answers 404 when neither `ADMIN_KEY` nor `METRICS_TOKEN` is set at 32 or more characters, and 401 for a wrong or missing key.

## Admin

All under `/admin`, with the header `X-Admin-Key` (or `Authorization: Bearer <ADMIN_KEY>`; `METRICS_TOKEN` is not accepted here). With no `ADMIN_KEY` set, or one shorter than 32 characters, the routes return 404. A wrong key is 401.

| Route | What it does |
|---|---|
| `POST /admin/repos` | Add or update a repo. Returns `{full_name, enabled, include_paths}` |
| `POST /admin/reindex` | Queue a full index. Returns `{"job_id": 12}`, 404 for an unknown repo, or 409 for one that is switched off |
| `GET /admin/jobs?status=failed` | The last 100 jobs. The `status` filter is optional |
| `POST /admin/jobs/{id}/retry` | Requeue a failed job. Returns `{"job_id", "status": "queued"}` |

**`POST /admin/repos`** takes:

```json
{"full_name": "owner/name", "enabled": true, "include_paths": null, "third_party_paths": null, "own_work": false}
```

- It answers 409 when GitHub says the repo is private or does not exist. Only adding or enabling a repo asks GitHub that.
- Enabling a repo or changing its rules queues one full job.
- Disabling it deletes its points, cancels its queued jobs and clears its indexed sha.

**`POST /admin/reindex`** takes `{"repo": "owner/name"}`. If a full job is already queued it returns that one.

**`GET /admin/jobs`** returns `id, repo, kind, status, attempts, error, created_at, finished_at` for each job. `kind` is `push`, `full` or `sweep`.

**`POST /admin/jobs/{id}/retry`** answers 409 `Only a failed job of an enabled repo can be retried` for any other job. The job indexes the current head, so it cannot wind the index back.
