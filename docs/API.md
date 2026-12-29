# API

What a caller sends and what comes back. What happens in between is in [ARCHITECTURE.md](ARCHITECTURE.md).

- **Bodies** are JSON, at most 1 MB (the GitHub webhook 5 MB). A larger body gets 413 before it is parsed.
- **Validation.** A body with an unknown field or a wrong value gets 422 with `{"detail": [{"loc", "msg", "type"}]}`, without a copy of the input. Only the voice endpoint ignores unknown fields.
- **Request id.** The server gives every response an `X-Request-Id` (`req_` and 16 hex characters). An id sent by the caller only goes to the log.
- **Other websites.** There are no CORS headers unless `ALLOWED_ORIGINS` lists the site. A listed one may use GET and POST, without credentials.
- **In the browser.** `/docs` lists all routes and can call them. The admin routes still need the key.

## Chat

### `POST /v1/chat/stream`

The web chat. The answer comes as server-sent events.

```json
{"message": "How does the HTTP server pick a worker thread?", "history": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello"}]}
```

- `message` has 1 to 2000 characters.
- `history` has at most 20 turns, with the roles `user` and `assistant`. A user turn has up to 2000 characters, an assistant turn up to 12000.

The history comes from the client, so nothing in it is trusted. A user turn that the guardrails would refuse is left out of what the model sees, together with the replies after it. An assistant turn that tries to change the rules is left out too. Only the message itself can get a request refused.

Events, in order ([with the calls behind them](ARCHITECTURE.md#a-web-question-step-by-step)):

| event | data |
|---|---|
| `meta` | `{"request_id": "req_..."}` |
| `status` | `{"stage": "retrieving"}`, then `{"stage": "writing"}` |
| `token` | `{"text": "..."}`, many times |
| `sources` | list of `{repo, path, sha, start_line, end_line, url, score, kind, origin}` |
| `done` | `{response, kind, ui, booking_confirmed, booking_details, truncated, tools, searched_repos, latency_ms}` |
| `error` | `{code, message, retryable, retry_after}`, plus `reason` on `rate_limited` |

When nothing else is sent for 10 seconds, a comment line (`: still working`) goes out. The page gives up after 35 seconds without a byte.

#### `sources`

- `kind` is `profile`, `doc`, `file_card`, `repo_card` or `code` (a window of the real file).
- `origin` is `own` or `third_party`.
- `url` opens the file on GitHub at these lines and this commit. For a repo card it opens the repo.

The list has the chunks of every repo that the answer or the question names, and of every file that the answer names. A chunk of my notes is in it only when no repo is, or when the answer has words that only this chunk has. When that leaves nothing, all chunks are listed, unless a live tool answered. The list is empty when `done.kind` is not `answer`.

#### `done`

| Field | What it holds |
|---|---|
| `response` | The final text. It is all `token` texts together, except when the server puts its own sentence there: for a booking, and when the model says that a time is free without looking it up |
| `kind` | What the reply is, see below |
| `ui` | What the page should show under the reply, or `null` |
| `booking_confirmed` | `true` after a booking was made |
| `booking_details` | Then `{booking_id, date, time, email, meet_url}`, else `null` |
| `truncated` | `true` when the model hit its token cap |
| `tools` | Names of the tools that ran, in order |
| `searched_repos` | How many repos the search looked in, or `null` without a search |
| `latency_ms` | `{retrieve, first_token, total}` and the parts listed under [the trace](#get-v1tracerequest_id). `first_token` is `null` when the model was not called |

| `kind` | The reply is |
|---|---|
| `answer` | An answer, also one that says which detail is missing |
| `private` | The fixed sentence for private matters |
| `not_covered` | "I don't have that detail.", alone or with the hint to ask me |
| `off_topic` | The fixed reply to an off-topic request or an attempt to change the rules |

| `ui` | The page shows |
|---|---|
| `{"type": "calendar"}` | A form to pick a day |
| `{"type": "confirm"}` | A button for the yes that the reply asks for |
| `{"type": "booking", "date", "slots"}` | The free times of a day, always as Cal.com gave them |

#### `error`

| Code | When |
|---|---|
| `rate_limited` | The gateway answered 429. `reason` is `rate_limit_exceeded`, `user_rate_limit_exceeded` or `budget_exceeded` |
| `model_busy` | The first text did not come in time, and there is no direct fallback |
| `model_unavailable` | The gateway or the model is down, the gateway refused the request, the direct fallback is over its cap, or no model is configured |
| `internal` | Anything else |

`retryable` is `false` for `internal` and for a spent budget. `retry_after` is a number of seconds for the first two codes and `null` for the others. The branches that lead to each code are drawn in [DECISIONS.md](DECISIONS.md#model-calls-gateway-first-direct-fallback).

## Job match

### `POST /v1/match/stream`

Checks a pasted job description against my files ([the steps](ARCHITECTURE.md#a-job-description-step-by-step)). The request is `{"text": "..."}` with 1 to 8000 characters. The answer is a stream like the one of the chat.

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
| `message` | A sentence when the text does not read like a job description and nothing was checked, else `null` |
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

All three are `retryable`.

## Voice

### `POST /chat/completions`

Vapi's custom LLM endpoint, in OpenAI's chat completion format.

- **Auth.** `Authorization: Bearer <VAPI_SECRET>` or `X-Vapi-Secret: <VAPI_SECRET>`, checked before the body is read. Anything else gets 401, and so does every request when no secret is configured.
- **Request.** `{"messages": [...], "stream": true|false, "call": {"id": "..."}}`. Other fields are ignored, and messages that are too long are cut to the limits of the chat. `call.id` is the visitor id. Without one it is the address of the client.
- **Response.** A `chat.completion` object, or `chat.completion.chunk` frames that end with `data: [DONE]`. No sources.
- **Problems are spoken,** with status 200: a body that cannot be read, a slow or broken model, a limit of the gateway ("I am getting too many requests, please try again in N seconds.") and any other error.

## Booking

| Route | What it returns |
|---|---|
| `GET /v1/availability?date=YYYY-MM-DD` | `{date, available_slots, count}` |
| `GET /v1/calendar/slots?date=YYYY-MM-DD` | `{slots}`, the shape the page uses |

- **Time zone.** Every time is in IST (Asia/Kolkata), and the routes take only a date.
- **Dates.** From today up to 60 days ahead, anything else is 400.
- **Errors.** 503 "Booking is unavailable right now." without `CAL_API_KEY` and a numeric `CAL_EVENT_TYPE_ID`, and 502 when Cal.com fails. Cal.com's own error text goes only to the log, without email addresses.
- **Cache.** The times of a day are kept for 60 seconds.

A meeting is booked in the chat or on the phone, not with these routes. The model asks for the tool twice, and the server decides both times: first it only asks the visitor, then it books.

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

It books only when three things hold:

1. The reply before was Diablo's own question about exactly this day, time, name and email.
2. The server has a record that it asked this visitor that question in the last 15 minutes. So a question that a client writes into the history itself is not enough.
3. The message is a plain yes.

What else can happen:

- **A day that cannot be booked,** because it is past, too far ahead or not in the calendar, is refused before the visitor is asked to confirm.
- **A closed page** does not stop a booking halfway.
- **An unclear answer from Cal.com,** without a booking id: the visitor is told that the booking may or may not exist.
- **A restart** loses the records, which are only hashes in memory. The visitor is asked once more.
- **Cancelling or moving** works only with the links in the email from Cal.com.

## Push to index

### `POST /webhooks/github`

The push webhook of GitHub, with content type `application/json`.

| Case | Status | Body |
|---|---|---|
| Push to the default branch of a known repo | 200 | `{"queued": true, "job_id": 12}` |
| A job for the repo is already queued | 200 | `{"queued": false, "reason": "already_queued"}` |
| The same `X-GitHub-Delivery` again | 200 | `{"queued": false, "reason": "duplicate"}` |
| `ping` or another event, an unknown or disabled repo, another branch, a deleted branch | 200 | `{"queued": false, "reason": "ignored"}` |
| Missing or wrong `X-Hub-Signature-256`, or no `GITHUB_WEBHOOK_SECRET` set | 401 | `{"detail": "Invalid signature"}` |
| Push without `X-GitHub-Delivery` | 400 | `{"detail": "Missing X-GitHub-Delivery"}` |
| Push payload that cannot be read | 400 | `{"detail": "Unreadable push payload"}` |
| Body over 5 MB | 413 | `{"detail": "Payload too large"}` |
| Database down | 500 | `{"detail": "Could not store the event"}` |

Sending a stored delivery again is a `duplicate`, so a failed job is started again with `POST /admin/jobs/{id}/retry`. A delivery that never arrived is caught by the next push or by the hourly check ([TOOLS_AND_INDEXING.md](TOOLS_AND_INDEXING.md#a-push-step-by-step)).

## Status and traces

### `GET /v1/status`

Public. This is what the metrics page shows. It is built at most once in 30 seconds, and a field without data is `null`.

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
  "features": {"booking": false, "voice": true, "voice_number": "<number>", "live_metrics_url": "<url>"},
  "usage": {"answers_24h": <n>, "answers_7d": <n>, "answers_total": <n>},
  "history": {"kept_days": 30, "answers_by_day": [{"day": "2026-12-26", "answers": <n>}], "answers_by_second": [<n>, ...]},
  "tools": {"calls_7d": <n>, "ok_7d": <n>, "success_rate_7d": <0..1>, "by_tool": [{"name": "get_cp_profiles", "calls": <n>, "ok": <n>}]},
  "answer_eval": {"right": <n>, "n": <n>, "groups": {"right_tool": {"right": <n>, "n": <n>}, ...}, "lookup_only": <n>, "run_at": "...", "server_version": "..."},
  "match_eval": null,
  "webhooks": {"enabled": false, "last_received_at": null, "received_7d": <n>}
}
```

- **The three evals** come from files in `backend/eval/results/`: `eval` from `latest.json`, `answer_eval` from `cases_holdout.json` ([the 196 questions](TESTING.md#tools-and-answers-196-questions)) and `match_eval` from `match.json` ([job match](TESTING.md#job-match)). A missing file gives `null`. `lookup_only` counts misses whose answer was right, but which ran a live lookup that was not needed.
- **The other numbers** are counted from the stored traces and jobs, so they cover 30 days at most. `latency_ms` is about answers without an error in the last 24 hours, and its first token about the web only.
- `gateway.state` is `up`, `down`, `unknown`, or `off` when no gateway is configured. The list next to it is from the gateway's own `/v1/status`.
- `answers_by_day` has the last 14 days in UTC, the oldest first. `answers_by_second` has 11 numbers: answers that took under 1 s, 1 to 2 s and so on, and 10 s or more.
- `voice_number` and `live_metrics_url` are there only when they are configured.

### `GET /v1/live`

Public. My numbers from Codeforces, LeetCode, AtCoder and CodeChef, and a summary from GitHub.

```text
{
  "fetched_at": "...",
  "cp": [{
    "site": "codeforces", "label": "Codeforces", "handle": "...", "url": "https://codeforces.com/profile/...",
    "ok": true, "rating": <n>, "max_rating": <n>, "rank": "...", "solved": null, "contests": <n>,
    "recent": [{"problem": "...", "verdict": "Accepted", "lang": "...", "at": "..."}],
    "fetched_at": "..."
  }],
  "github": {"public_repos": <n>, "latest_push": {"repo": "...", "url": "https://github.com/...", "pushed_at": "..."}}
}
```

- A site that cannot be read has `ok: false`, `null` numbers and an empty `recent`. The route still answers 200. `recent` has at most 5 submissions.
- `latest_push` is the last pushed repo that is not a fork.
- A site is asked at most once in 10 minutes, GitHub once in 5, and after a failure once a minute.

### `GET /v1/index/status`

`full_name`, `indexed_sha`, `indexed_at` and `status` of every enabled repo, the number of `queued`, `running` and `failed` jobs, and `chunks`, the number of items in Qdrant.

### `GET /v1/trace/{request_id}`

The times and files behind one answer, without any message text. 404 if the id is unknown, 503 if the database is down.

| Field | What it holds |
|---|---|
| `request_id`, `channel`, `created_at` | Which answer it is. The channel is `web`, `voice` or `match` |
| `stages` | Milliseconds of `guardrails`, `retrieve`, `model` and `tools`. For a job match `read`, `retrieve` and `check` |
| `parts` | Pieces of a stage as `{name, ms, part_of}`. `search` and `read_code` are part of `retrieve`. `model_wait` (until the first piece of the stream) and `thinking` (from there to the first text) are part of `model` |
| `first_token_ms`, `total_ms` | Times from the request |
| `chunks` | Every chunk the model was given, in that order, with `rank`, `score`, `kind` and `used`, which is true when the page lists it as a source |
| `provider`, `fallback` | Who answered, and whether it was the direct fallback |
| `tools` | Each tool call as `{name, ok, ms}`, with `routed: true` when the server ran it before the model call |

A trace from before 27 December 2026 has only the listed chunks, without `kind` and `used`.

## Health

| Route | Meaning |
|---|---|
| `GET /health` | The process is up |
| `GET /ready` | Postgres answers and Qdrant has at least one item, otherwise 503. The body has `ready`, `checks` and `features` |
| `GET /metrics` | Prometheus text ([the metrics](OPERATIONS.md#metrics)) |

`/metrics` takes `Authorization: Bearer <METRICS_TOKEN>`, which opens only this route, or the admin key. It answers 401 for a wrong key, and 404 when neither is set with at least 32 characters.

## Admin

All routes need the header `X-Admin-Key: <ADMIN_KEY>` or `Authorization: Bearer <ADMIN_KEY>`. A wrong key gets 401. Without an `ADMIN_KEY` of at least 32 characters the routes answer 404.

| Route | What it does |
|---|---|
| `POST /admin/repos` | Adds or changes a repo. Returns `{full_name, enabled, include_paths}` |
| `POST /admin/reindex` | Queues a full index for `{"repo": "owner/name"}` and returns `{"job_id": 12}`. 404 for an unknown repo, 409 for one that is switched off |
| `GET /admin/jobs?status=failed` | The last 100 jobs with `id, repo, kind, status, attempts, error, created_at, finished_at`. The filter is optional, and `kind` is `push`, `full` or `sweep` |
| `POST /admin/jobs/{id}/retry` | Queues a failed job again and returns `{"job_id", "status": "queued"}`. 409 for any other job |

`POST /admin/repos` takes:

```json
{"full_name": "owner/name", "enabled": true, "include_paths": null, "third_party_paths": null, "own_work": false}
```

- It answers 409 when GitHub has no public repo with this name.
- Enabling a repo or changing its rules queues one full index.
- Disabling it deletes its items and cancels its queued jobs.
