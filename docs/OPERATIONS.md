# Operations

What I do when something is wrong, how I watch Diablo and back it up, and how to run it on a laptop. How a version gets onto the server is in [DEPLOYMENT.md](DEPLOYMENT.md).

On the server every command runs in `/srv/diablo`. The `.env` there has `COMPOSE_FILE=docker-compose.prod.yml`, so a plain `docker compose` means the production file.

## Health and status

| Look at | It shows |
|---|---|
| `GET /health` | The process is up, and nothing else. The health check of the container uses it |
| `GET /ready` | 200 when Postgres answers and Qdrant has items. Otherwise 503, and `checks` in the body says which one is missing |
| `/status`, or `GET /v1/status` | The running version, how fresh the index is, times, the state of the gateway, errors |
| `GET /admin/jobs?status=failed` | Failed index jobs with their error (needs `X-Admin-Key`) |

## When something is wrong

| Symptom | Check | Fix |
|---|---|---|
| The site does not load, or gives a 502 after 15 seconds | `docker compose ps`, `docker compose logs --tail 100 diablo` | The 502 is from Caddy, which waited 15 s for the app. If the app is fine and Caddy does not know the site, run `scripts/caddy-site.sh` |
| A deploy run is red | The log of the run, `/srv/deploy/deploys.log` | It depends on the [exit code](#a-red-deploy-run) |
| The new version does not start, and its log shows a migration error | `docker compose logs diablo` | `deploy.sh` puts the old version back by itself. The dump from before the deploy is in `/srv/backups/diablo` |
| `/ready` is 503 | `checks` in the body | Qdrant is empty: `scripts/first-index.sh`. Postgres is down: `docker compose up -d postgres` |
| Answers do not know a recent push | `/v1/index/status` and the failed jobs | Fix the cause (often GitHub's rate limit or a missing token), then `POST /admin/jobs/{id}/retry`. The hourly check also finds repos that fell behind |
| Webhook deliveries show 401 on GitHub | The secret on both sides | [Set it again](#webhook) |
| Webhook deliveries show 500 | Postgres | Start it. The next push or the hourly check catches up |
| The chat says the model is down (`model_unavailable`) | `providers` in `/v1/status`, and `cd /srv/gateway && docker compose ps` | Start the gateway. `GATEWAY_KEY` has to be the key that it gave Diablo |
| Visitors see "busy" (`model_busy`) | The gateway and its provider | The model is slow to start. `GATEWAY_FIRST_TOKEN_TIMEOUT_S` is how long Diablo waits |
| Visitors see "too fast" or a spent budget (`rate_limited`) | The limits of Diablo's key in the gateway | Change them there |
| Voice calls get 401 | `VAPI_SECRET` on the server and in the assistant | Make them equal and run `vapi_setup.py` |
| Booking is unavailable | `features.booking` in `/v1/status` | Set `CAL_API_KEY` and a numeric `CAL_EVENT_TYPE_ID` in `.env`, then `docker compose up -d diablo` |
| One answer looks wrong | `/v1/trace/<request id>`, or "How this was answered" on the page | See which files the model was given |
| No answer knows one file of a repo | The log for "matches the secrets filter" | Something in the file looks like a key, so it is left out on purpose |
| Prometheus says Diablo is down, but the site works | `/srv/gateway/monitoring/diablo_token` | It has to hold `METRICS_TOKEN` and belong to user 65534. The next deploy writes it again |
| `docker compose up` started the wrong stack | `docker compose ps` shows `diablo-dev` | Stop it and put `COMPOSE_FILE` back into `.env`. The two stacks have volumes of their own, so no data is mixed |
| The disk is full | `df -h`, `docker system df` | [Disk and pruning](#disk-and-pruning) |

### A red deploy run

- **Exit 1:** the new version failed and the old one is back. Fix the cause and push again.
- **Exit 2:** the way back failed too, see [When a rollback fails](DEPLOYMENT.md#when-a-rollback-fails).
- **Exit 3:** refused before anything was changed. The message says why: a failed pull, a wrong image, an older commit.
- **Exit 4:** the new version runs, but a step after it failed (Caddy's site or the check through Caddy). Fix that, run `scripts/caddy-site.sh` and open the site.

## Monitoring

Prometheus, Grafana, Loki and Alertmanager run in the gateway project and watch both apps ([OBSERVABILITY.md](https://github.com/Raghavendra1729-cell/llm-gateway/blob/main/docs/OBSERVABILITY.md) in that repo). This repo adds `/metrics`, the alert rules in `monitoring/alerts.yml` and the dashboard in `monitoring/grafana/dashboards/`. The gateway mounts the last two from `/srv/diablo`, so a change to them arrives with the next deploy.

- **The public dashboard** is https://gateway-raghav.duckdns.org/grafana. It has a few panels about Diablo.
- **The full Diablo dashboard** is only reachable through a tunnel: `ssh -L 3001:127.0.0.1:3001 <my login>@diablo-raghav.duckdns.org`, then http://localhost:3001/grafana/.

### Alerts

| Alert | Fires when |
|---|---|
| `DiabloDown` | Prometheus cannot reach Diablo |
| `ModelCallsFailing` | more than 20% of the model calls fail for 10 minutes |
| `ChatErrorRateHigh` | more than 10% of the chat requests end in a server error for 10 minutes. A visitor who leaves or hits a limit does not count |
| `SlowFirstToken` | the p95 time to the first word is above 8 s for 10 minutes |
| `GatewayFallingBack` | a call went to the direct provider in the last 15 minutes |
| `DirectCapRefusing` | the cap on direct calls refused one |
| `IndexJobsFailing` | an index job used up its attempts in the last hour |
| `PushSlowToSearchable` | the p95 from push to searchable is above 5 minutes |
| `WebhooksRejected` | a webhook had a bad signature in the last hour |
| `HttpServerErrorsHigh` | more than 5% of all requests end in a 5xx for 10 minutes |
| `HttpSlowRequests` | the p95 of a route that does not stream is above 2 s for 10 minutes |

The gateway repo has the alerts for the server, the containers and the backups. Its `uptime.yml` workflow asks both sites from GitHub every 30 minutes, and GitHub emails me when that fails.

### Metrics

`GET /metrics` is Prometheus text and [needs a key](API.md#health). On the public host name Caddy answers 404, so only Prometheus reaches it, over the `monitor` network.

| Metric | What it measures | Labels |
|---|---|---|
| `diablo_http_requests_total` | Every request, also `/health` and the static files | `method`, `route` (the template, never the raw path), `status` (499 when the client left first) |
| `diablo_http_request_duration_seconds` | How long a route takes. For a stream it is the whole stream | `method`, `route` |
| `diablo_chat_requests_total` | Chat requests, web and voice | `outcome`: `ok`, `cancelled`, `timeout` (a voice turn over its deadline) or an [error code](API.md#error). `kind`: the kind of reply, `none` when the request failed |
| `diablo_first_token_seconds` | Time to the first word | |
| `diablo_answer_seconds` | Time to the end of the answer | |
| `diablo_retrieval_seconds` | Time to find the sources | |
| `diablo_llm_calls_total` | Model calls | `provider`: `gateway`, `direct`. `outcome`: `ok`, `error`, `rate_limited` |
| `diablo_llm_fallback_total` | Calls that went to the direct provider | |
| `diablo_llm_fallback_refused_total` | Direct calls that the cap refused | |
| `diablo_model_output_total` | What the model wrote. More `tool_invalid` means broken tool lines | `outcome`: `prose`, `tool`, `tool_invalid` |
| `diablo_tool_calls_total` | Tool calls, by the server or by the model | `tool`, `result`: `ok`, `error` |
| `diablo_webhooks_total` | Deliveries from GitHub | `result`: `queued`, `already_queued`, `duplicate`, `ignored`, `rejected` |
| `diablo_index_jobs_total` | Index jobs that ended | `status`: `done`, `failed`, `retry` |
| `diablo_push_to_searchable_seconds` | From the push to searchable | |
| `diablo_index_secret_skips_total` | Files that the secrets filter left out | |
| `diablo_build_info` | Always 1, for its label | `version`, the running commit |

Names that end in `_seconds` are histograms, and those in `_total` are counters. No label holds a visitor id, an address, a raw path or the text of a message.

## Backups and restore

- **What.** `scripts/backup.sh` dumps Diablo's Postgres (repos, index jobs, webhook deliveries and traces) with `pg_dump -Fc`, checks the file with `pg_restore --list` and writes it to `/srv/backups/diablo/`.
- **When.** Every night at 03:30 by cron (the lines are in `ops/crontab.example` of the gateway repo), and before a deploy that changes the migrations.
- **How long.** Daily dumps stay 14 days, those from before a deploy 30. The gateway's `BackupStale` alert fires when the newest good dump is older than 26 hours.
- **A second copy** goes to my Mac with the gateway repo's `scripts/pull-backups.sh`, which compares every checksum.
- **Qdrant needs no dump.** `scripts/first-index.sh` builds it again from GitHub. The first full index, 27 repos and 1,717 items, took a few minutes.
- **Restore test.** `scripts/restore-test.sh` puts the newest dump into a throwaway Postgres without a network, compares the row counts with the live database and removes it again. With `--exact` they have to be equal, which is for right after a backup. I ran it on fresh dumps before the reboot of the server in December 2026.
- **Restore for real:**
  1. `docker compose stop diablo`
  2. `docker compose exec -T postgres pg_restore -U diablo -d diablo --clean --if-exists < /srv/backups/diablo/<file>.dump`
  3. `docker compose start diablo`

## Logs

The app writes one JSON line per event: `ts`, `level`, `logger`, `msg`, `request_id` and extra fields. Every request is one line, but `/health`, `/ready` and `/metrics` only when they fail or take a second or more, because they were most of the lines.

The request id is in the `X-Request-Id` header of every response. It also goes to the gateway, so one request can be followed through both apps:

```bash
docker compose logs diablo | grep <request id>
cd /srv/gateway && docker compose logs gateway | grep <request id>
```

A container keeps about 50 MB of logs (5 files of 10 MB). Loki keeps the lines of both apps for 3 days, also across deploys, and the **Logs** dashboard in Grafana searches them. The address of a client is never logged.

## TLS

The gateway's Caddy gets and renews the certificates of both sites. `scripts/caddy-site.sh` writes Diablo's site block from `caddy-sites/diablo.caddy.template`, lets Caddy check it and reloads. If one of these steps fails, it puts the old file back.

## Memory limits

Each container has a `mem_limit` in `docker-compose.prod.yml`. The peaks are the highest working set that Prometheus saw on the server in the 4 days to 26 December 2026.

| Container | Limit | Measured peak |
|---|---|---|
| diablo | 5 GB | 2.34 GB |
| qdrant | 1 GB | 62 MB |
| postgres | 512 MB | 34 MB |

The limits are far above the peaks, so only a leak reaches one, and it ends in its own container. Diablo has the most room because the index worker and the embedding model run inside it. When it does reach its limit, Docker starts it again: the answer that was running is lost, new requests wait in Caddy, and a running index job runs again. The gateway's alerts `ContainerMemoryNearLimit` (above 90% for 10 minutes) and `ContainerOutOfMemory` cover every container.

## Disk and pruning

`deploy.sh` keeps the newest three images of Diablo and the ones a rollback needs, and removes the rest. `backup.sh` removes old dumps, and the logs have the cap above. When the disk is full anyway: `df -h`, `docker system df`, `docker images`, and remove what is old.

## Index, repos and voice

### Add a repo

New public repos [come in by themselves](TOOLS_AND_INDEXING.md#how-a-new-repo-gets-in). For any other one, add it to `backend/repos.yaml` and run `rebuild`, or do it at runtime:

```bash
curl -X POST https://diablo-raghav.duckdns.org/admin/repos -H "X-Admin-Key: $ADMIN_KEY" -H 'content-type: application/json' -d '{"full_name":"owner/name"}'
```

In `repos.yaml`, `third_party_paths` lists files that copy or speak as other people, and `own_work: true` marks a fork that is my own project.

### Rebuild the whole index

These run in the app container (`docker compose exec diablo ...`):

```bash
python -m src.indexing.cli rebuild                 # a full job for every repo in repos.yaml, for the worker
python -m src.indexing.cli rebuild --now           # the same, but run here and wait for it
python -m src.indexing.cli index-repo OWNER/NAME   # one repo, at the head of its default branch
python -m src.indexing.cli record-indexed          # rows for repos that are in Qdrant and have none in Postgres
```

On the server, `scripts/first-index.sh` runs `rebuild --now` and needs `GITHUB_TOKEN` in `.env`. Files that did not change are skipped, so it is quick when the index is up to date. To start from empty, delete the collection in Qdrant first.

### Webhook

`backend/scripts/register_webhooks.py` creates the push webhook on every repo in `repos.yaml`, or gives an existing one the current secret, which is also how to change the secret. Then it pings each webhook and exits 1 when GitHub did not get a 2xx back. `--check` changes nothing.

It needs `GITHUB_TOKEN`, `GITHUB_WEBHOOK_SECRET` and `PUBLIC_URL`. The token on the server is read-only and may not manage webhooks, so I run the script from my Mac with another one.

### Voice

`backend/scripts/vapi_setup.py` creates the assistant at Vapi, or updates it when `VAPI_ASSISTANT_ID` is set. It needs `VAPI_API_KEY`, `PUBLIC_URL` and the same `VAPI_SECRET` as the server, and it turns recording off. The voice line is experimental.

## Running it on a laptop

The app needs only Docker with Compose ([the short way, with a mock model](../README.md#run-it)). The tests and the API without Docker need Python 3.13, and the chat page needs Node 24.

### With real models

Diablo calls my LLM gateway on port 8100, which calls a hosted model or Sasta Ollama on port 8000.

1. Start the gateway (and Sasta Ollama, if it should answer) from their own folders.
2. Make a key for Diablo in the gateway folder:
   ```bash
   docker compose exec -T gateway python -m scripts.seed_key --name diablo-local --rpm 120 --tpm 60000 --daily 5000000 --user-rpm 10
   ```
3. Start Diablo with that key, and fill the index the first time:
   ```bash
   export GATEWAY_KEY=<diablo key from the gateway>
   GIT_SHA=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.connected.yml up -d --build
   docker compose -f docker-compose.yml -f docker-compose.connected.yml exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
   ```
4. Open http://localhost:8200, and `/status` for the metrics page.

`index-corpus` uses the fixed commits of the eval. `/ready` says 503 until the first file is in.

### API without Docker, and the UI dev server

```bash
docker compose up -d postgres qdrant mock-llm
cd backend
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
GATEWAY_URL=http://localhost:8300/v1 .venv/bin/uvicorn main:app --port 8200 --reload
# in a second terminal
cd chat-ui && npm install && npm run dev    # http://localhost:5175, proxied to 8200
```

For the real gateway use `GATEWAY_URL=http://localhost:8100/v1 GATEWAY_KEY=<diablo key>`. With `QDRANT_COLLECTION=diablo_eval` it answers from the index of the eval.

### Ports

Ports 8200, 5434, 6335 and 8300 move with `DIABLO_PORT`, `DIABLO_PG_PORT`, `DIABLO_QDRANT_PORT` and `DIABLO_MOCK_PORT`. `docker compose down` stops everything, and with `-v` it drops the index too.
