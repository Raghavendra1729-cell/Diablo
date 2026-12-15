# API

All bodies are JSON. Unknown fields are rejected with 422 (the voice endpoint ignores them instead), and a 422 body is `{"detail": [{"loc", "msg", "type"}]}` with no copy of the input. Every response has an `X-Request-Id` header. The server makes the id (`req_` and 16 hex characters); an id sent by the caller is only written to the log as `client_request_id`.

## Chat

### `POST /v1/chat/stream`

The web chat, as server-sent events. It is the only chat endpoint.

Request:

```json
{"message": "How does the HTTP server pick a worker thread?", "history": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello"}]}
```

`message` 1 to 2000 characters, `history` at most 20 turns, roles `user` and `assistant` only (a user turn up to 2000 characters, an assistant turn up to 12000). The channel is always web here. Visitor text is not HTML-stripped; the UI renders markdown without raw HTML.

Events, in order:

| event | data |
|---|---|
| `meta` | `{"request_id": "req_..."}` |
| `status` | `{"stage": "retrieving"}`, then `{"stage": "writing"}` |
| `token` | `{"text": "..."}`, many times |
| `sources` | list of `{repo, path, sha, start_line, end_line, url, score, kind, origin}` |
| `done` | `{response, ui, booking_confirmed, booking_details, truncated, latency_ms}` |
| `error` | `{code, message, retryable, retry_after}`, plus `reason` on `rate_limited` |

- `sources`: `kind` is `profile`, `doc`, `file_card`, `repo_card` or `code` (a window read from GitHub). `origin` is `own` or `third_party`. `url` points at the file and lines on GitHub at that commit; for a repo card it is the repo page. The list is empty when the answer is a refusal, including the refusal for private matters (pay, age, religion, politics, health, relationship status, exact address, gender, orientation, nationality, family contact details), which is sent without calling the model.
- `done`: `response` equals the streamed tokens joined; a streamed answer is never replaced. `ui` is `{"type": "calendar"}`, or `{"type": "booking", "date", "slots"}` where the slots come only from a `check_availability` result, or `null`. `booking_details` is `{booking_id, date, time, email, meet_url}` after a booking. `truncated` is true when the model hit its token cap. `latency_ms` is `{retrieve, first_token, total}`.
- `error` codes:
  - `rate_limited`: the gateway answered 429. `retry_after` in seconds, `reason` is `rate_limit_exceeded`, `user_rate_limit_exceeded` or `budget_exceeded`. A spent budget is `retryable: false`.
  - `model_busy`: the first token did not arrive in time while the gateway is up and there is no direct fallback. The message says when to retry (`MODEL_BUSY_RETRY_AFTER_S`, default 20).
  - `model_unavailable`: the gateway or model is down.
  - `internal`: anything else.

## Voice

### `POST /chat/completions`

Vapi's custom LLM endpoint, OpenAI chat completion format.

- Auth: `Authorization: Bearer <VAPI_SECRET>` or `X-Vapi-Secret: <VAPI_SECRET>`. Without a match, 401 `{"detail": "Unauthorized"}`. With no `VAPI_SECRET` configured, every request is 401.
- Request: `{"messages": [...], "stream": true|false, "call": {"id": "..."}}`. Other fields are ignored. `call.id` is used as the visitor id.
- Response: an OpenAI `chat.completion` object, or `chat.completion.chunk` SSE frames (a role chunk, content chunks, a stop chunk) ending with `data: [DONE]` when `stream` is true. No sources.
- Problems are spoken, with status 200: an empty or unreadable message list, a model outage, a gateway 429 ("I am getting too many requests, please try again in N seconds.") and an internal error each get a short spoken line. Overlong messages are cut to the chat limits.

## Booking

| Route | What it does |
|---|---|
| `GET /v1/availability?date=YYYY-MM-DD` | `{date, available_slots, count}` for a day |
| `GET /v1/calendar/slots?date=YYYY-MM-DD` | `{slots}`, the shape the calendar widget uses |

Booking is pinned to IST (Asia/Kolkata): the routes take a date only and every time is IST. A date must be from today up to 60 days ahead, otherwise 400 `Pick a date from today up to 60 days ahead.`; a malformed date is 400 too. Without `CAL_API_KEY` both routes return 503 `{"detail": "Booking is unavailable right now."}`. A Cal.com error returns 502 with a plain message; Cal.com's own error body goes to the log, never to the caller. Slots are cached for 60 seconds.

Booking itself happens in chat after the visitor confirms (see DESIGN.md). Cancelling or moving a booking is not done in chat or voice; the visitor uses the links in the Cal.com confirmation email.

## Push to index

### `POST /webhooks/github`

GitHub push webhook. Content type `application/json`.

| Case | Status | Body |
|---|---|---|
| Body over 5 MB | 413 | `{"detail": "Payload too large"}` |
| Missing or wrong `X-Hub-Signature-256` | 401 | `{"detail": "Invalid signature"}` |
| `ping` or another event | 200 | `{"queued": false, "reason": "ignored"}` |
| Push without `X-GitHub-Delivery` | 400 | `{"detail": "Missing X-GitHub-Delivery"}` |
| Push payload that cannot be read | 400 | `{"detail": "Unreadable push payload"}` |
| Same `X-GitHub-Delivery` again | 200 | `{"queued": false, "reason": "duplicate"}` |
| Unknown or disabled repo, other branch, branch deleted | 200 | `{"queued": false, "reason": "ignored"}` |
| A job for the repo is already queued | 200 | `{"queued": false, "reason": "already_queued"}` |
| Push to the default branch of a known repo | 200 | `{"queued": true, "job_id": 12}` |
| Database down | 500 | `{"detail": "Could not store the event"}` |

A redelivery of a stored delivery id is a `duplicate`, so to recover a failed job use `POST /admin/jobs/{id}/retry`. A missed delivery is caught by the next push or by the daily sweep (DESIGN.md).

## Status and traces

### `GET /v1/status`

Public. Fields that have no data yet are `null`. The whole response is cached for 5 seconds.

```
{
  "version": "<GIT_SHA or dev>",
  "index": {"repos": <repos in Qdrant>, "last_indexed_at": null, "push_to_searchable_s": {"p50": null, "p95": null, "n": 0}},
  "eval": {"git_sha": "...", "git_dirty": false, "run_at": "...", "k": <top_k>, "holdout_n": <n>, "holdout_hit_rate": <0..1>, "holdout_mrr": <0..1>, "code_read_n": <n>, "code_read_hit_rate": <0..1>},
  "latency_ms": {"first_token": {"p50": null, "p95": null}, "total": {"p50": null, "p95": null}, "n": 0},
  "providers": {
    "gateway": {"url_configured": true, "state": "up", "providers": [{"name": "mock", "healthy": true, "last_seen": null}]},
    "fallbacks_24h": <n>,
    "errors_24h": {"model_unavailable": <n>, "model_busy": <n>, "rate_limited": <n>}
  },
  "features": {"booking": false, "voice": false}
}
```

This shows the shape, not a measured run.

- `index.repos` counts the repos in the vector index, so it is filled after `index-corpus` too. `last_indexed_at` and `push_to_searchable_s` come from Postgres, so they stay empty until the worker has indexed a repo.
- `eval` is read from `backend/eval/results/latest.json`, or `null` if that file is missing or has another shape.
- `latency_ms` covers answers without an error in the last 24 hours; first token is web only.
- `providers.gateway.state` is `up`, `down` or `unknown`, read from the gateway's `/v1/status` at most every 15 seconds. `providers` is that endpoint's list of `name`, `healthy` and `last_seen`, or `null`. `fallbacks_24h` counts answers that used the direct provider. `errors_24h` counts failed chats in the last 24 hours by code.
- `features.voice` is true when `VAPI_SECRET` is set, `features.voice_number` appears when `VOICE_NUMBER` is set, and `features.booking` is true when `CAL_API_KEY` is set.

### `GET /v1/index/status`

Per-repo `full_name, indexed_sha, indexed_at, status, last_error` from Postgres, job counts (`queued`, `running`, `failed`), and `chunks`, the number of points in Qdrant.

### `GET /v1/trace/{request_id}`

`request_id`, `channel`, `created_at`, stages with milliseconds, the sources with rank and score, provider and fallback flag. 404 if unknown, 503 if the database is down. No message text is stored.

## Health

| Route | Meaning |
|---|---|
| `GET /health` | The process is up |
| `GET /ready` | Qdrant has the collection with at least one point and Postgres answers; 503 otherwise. The body has `checks` (`qdrant`, `postgres`, `chunks`) and `features` (`booking`, `model_direct_fallback`) |
| `GET /metrics` | Prometheus text: `diablo_llm_calls_total`, `diablo_llm_fallback_total`, `diablo_model_output_total` (outcome `prose`, `tool` or `tool_invalid`), `diablo_webhooks_total`, `diablo_index_jobs_total`, `diablo_push_to_searchable_seconds`, `diablo_index_secret_skips_total`. Needs `X-Admin-Key` when `ADMIN_KEY` is set |

## Admin

All under `/admin`, header `X-Admin-Key`. With no `ADMIN_KEY` set the routes return 404; a wrong key is 401. None of them calls GitHub.

| Route | Body | What it does |
|---|---|---|
| `POST /admin/repos` | `{"full_name": "owner/name", "enabled": true, "include_paths": null, "third_party_paths": null, "own_work": false}` | Add or update a repo. Returns `{full_name, enabled, include_paths}`. Enabling a repo or changing its rules queues one full job; disabling it deletes its points, cancels its queued jobs and clears its indexed sha |
| `POST /admin/reindex` | `{"repo": "owner/name"}` | Queue a full index (or return the full job already queued) as `{"job_id": 12}`; 404 for an unknown repo |
| `GET /admin/jobs?status=failed` | | Last 100 jobs: `id, repo, kind, status, attempts, error, created_at, finished_at`. `kind` is `push`, `full` or `sweep` |
| `POST /admin/jobs/{id}/retry` | | Requeue a failed job: 200 `{"job_id", "status": "queued"}`, or 409 `Only a failed job can be retried`. The job indexes the current head, so it cannot wind the index back |
