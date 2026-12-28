# Operations

How I run Diablo, watch it, back it up, and what I do when something is wrong. How a version gets onto the server is in [DEPLOYMENT.md](DEPLOYMENT.md).

On the server every command below runs in `/srv/diablo`, and `.env` there has `COMPOSE_FILE=docker-compose.prod.yml`, so a plain `docker compose` means the production file.

## Health and status

| Endpoint | For |
|---|---|
| `GET /health` | The process is up. The container health checks use it, and it checks nothing else |
| `GET /ready` | 200 only when Qdrant has the collection with at least one chunk and Postgres answers. 503 otherwise, with `checks` in the body |
| `GET /v1/status` | The deployed commit, index freshness, eval numbers, latency, gateway state, errors and features |
| `GET /v1/index/status` | Per repo the indexed commit and time, job counts, chunk count |
| `GET /admin/jobs?status=failed` | The last 100 index jobs with the error text (needs `X-Admin-Key`). Retry with `POST /admin/jobs/{id}/retry` |

## When something is wrong

| Symptom | Check | Fix |
|---|---|---|
| Site does not load, or shows a 502 after 15 seconds | `curl -i https://diablo-raghav.duckdns.org/health`; `docker compose ps`; `docker compose logs --tail 100 diablo` | A 502 comes from Caddy: it waited 15 s for the app. If the app is restarting, read the log. If Caddy lacks the site, `scripts/caddy-site.sh` |
| A deploy run is red | The run's log; `ssh ... status`; `/srv/deploy/deploys.log` | It depends on the exit code, see [below](#a-red-deploy-run) |
| App container fails after a deploy and the log shows a migration error | `docker compose logs diablo` | In production a failed migration stops the app. `deploy.sh` rolls back; the pre-deploy dump is in `/srv/backups/diablo` if the data needs restoring |
| `/ready` is 503 | The `checks` in its body | Qdrant empty: run `scripts/first-index.sh` (or `rebuild --now`). Postgres down: `docker compose up -d postgres` |
| Answers do not know a recent push | `/v1/index/status`, `GET /admin/jobs?status=failed` | Fix the cause (often the GitHub rate limit or a missing token), then `POST /admin/jobs/{id}/retry`. The hourly sweep also queues repos that fell behind |
| Webhook deliveries show 401 on GitHub | The webhook secret on both sides | Make them equal |
| Webhook deliveries show 500 | Postgres | Start it. The next push or the sweep catches up; a redelivery of the same delivery id only returns `duplicate` |
| Chat says `model_unavailable` | `/v1/status` `providers`; the gateway project (`cd /srv/gateway && docker compose ps`) | Diablo's direct fallback is off on the VM, so the gateway has to be up. Start it, and check `GATEWAY_KEY` is the key the gateway gave Diablo |
| Visitors see "busy" (`model_busy`) | The model is slow to give a first token | Check the gateway and the model provider; `GATEWAY_FIRST_TOKEN_TIMEOUT_S` sets the limit |
| Visitors see "too fast" or a budget notice (`rate_limited`) | The gateway's limits for Diablo's key | Raise them in the gateway, not here |
| A request gets 413 | Its size | Request bodies are capped at 1 MB (the webhook at 5 MB); a real chat request is far smaller |
| Voice calls get 401 | `VAPI_SECRET` on the server and in the assistant's model headers | Make them equal; rerun `vapi_setup.py` |
| Booking says unavailable | `features.booking` on the status page, the start-up log | Set `CAL_API_KEY` and a numeric `CAL_EVENT_TYPE_ID` in `.env` and redeploy or `docker compose up -d diablo` |
| One answer looks wrong | `/v1/trace/<request id>` (the id is in the response header and the UI's trace drawer) | Check which items were used |
| A repo answers nothing about one file | Logs for "matches the secrets filter", `diablo_index_secret_skips_total` | The file has something that looks like a key; it is left out on purpose |
| Prometheus shows the Diablo target down | The Prometheus page, Status, Targets; `/srv/gateway/monitoring/diablo_token` | The file must match `METRICS_TOKEN` and belong to user 65534. Run a deploy, which writes it, or fix the owner and restart Prometheus |
| `docker compose up` started the wrong stack | `docker compose ps` shows `diablo-dev` or the wrong project | Stop it, and put `COMPOSE_FILE=docker-compose.prod.yml` in `/srv/diablo/.env`. No data is mixed, see [below](#the-wrong-stack) |
| Disk full | `df -h`, `docker system df` | See [Disk and pruning](#disk-and-pruning) |

### A red deploy run

- **Exit 1:** it already rolled back. Fix the cause and push again.
- **Exit 2:** see [When a rollback fails](DEPLOYMENT.md#when-a-rollback-fails).
- **Exit 3:** refused with nothing touched. Read the message (pull failed, wrong image, older commit).
- **Exit 4:** the new version is running and was not rolled back, but the Caddy site or the proxy check failed. Fix that, run `scripts/caddy-site.sh`, and check the public URL.

### The wrong stack

The dev compose project is called `diablo-dev`, so its volumes (`diablo-dev_diablo_pg`) are separate from the production ones (`diablo_prod_pg`, `diablo_prod_qdrant`).

## Monitoring

Prometheus, Grafana, Loki and Alertmanager run in the gateway project and watch both apps ([OBSERVABILITY.md](https://github.com/Raghavendra1729-cell/llm-gateway/blob/main/docs/OBSERVABILITY.md) in that repo). This repo adds three things: `/metrics`, the alert rules in `monitoring/alerts.yml`, and the dashboard in `monitoring/grafana/dashboards/`. The gateway's Compose files mount the last two from `/srv/diablo`, so a change reaches the server with the next deploy.

- **The public view** is https://gateway-raghav.duckdns.org/grafana. It has a few Diablo panels: whether it is up, its answer times and its tools.
- **The full Diablo dashboard** has chat requests and replies by kind, first word and answer times, search time, model calls, fallbacks, tool calls, index jobs, push to searchable, webhooks, HTTP rates, errors and durations, and the running version. Open it from my Mac with a tunnel, `ssh -L 3001:127.0.0.1:3001 <my login>@diablo-raghav.duckdns.org`, at http://localhost:3001/grafana/.

### Alerts

| Alert | Fires when |
|---|---|
| `DiabloDown` | Prometheus cannot scrape Diablo |
| `ModelCallsFailing` | more than 20% of model calls fail for 10 minutes |
| `ChatErrorRateHigh` | more than 10% of chat requests end in a server error for 10 minutes. A visitor pressing stop or hitting a limit does not count |
| `SlowFirstToken` | the p95 time to the first word is above 8 s for 10 minutes |
| `GatewayFallingBack` | a call went to the direct provider in the last 15 minutes |
| `DirectCapRefusing` | the per-minute cap on direct calls refused one |
| `IndexJobsFailing` | an index job used up its attempts in the last hour |
| `PushSlowToSearchable` | the p95 from push to searchable is above 5 minutes |
| `WebhooksRejected` | a webhook had a bad signature in the last hour |
| `HttpServerErrorsHigh` | more than 5% of all HTTP requests end in a 5xx for 10 minutes |
| `HttpSlowRequests` | the p95 of a route that does not stream is above 2 s for 10 minutes |

The gateway repo adds the ones for the server and the containers, for old backups, and for the public sites, and its `uptime.yml` workflow asks both sites from GitHub every 30 minutes. GitHub emails me when a run fails.

### Metrics

`GET /metrics` is Prometheus text. Counters get a `_total` suffix and the histograms get `_bucket`, `_sum` and `_count`. Python process metrics (`process_*`, `python_*`) are in the output too.

| Metric | Type | Labels | What it tells you |
|---|---|---|---|
| `diablo_http_requests_total` | counter | `method`, `route`, `status` | Request rate and error rate for every endpoint, not only chat |
| `diablo_http_request_duration_seconds` | histogram | `method`, `route` | How long each endpoint takes, 0.01 to 60 s. For the chat stream this is the whole stream |
| `diablo_llm_calls_total` | counter | `provider`, `outcome` | Model calls and how they ended |
| `diablo_llm_fallback_total` | counter | none | Calls sent to the direct provider. With no gateway this counts every call |
| `diablo_model_output_total` | counter | `outcome` | What the model returned. A rise in `tool_invalid` means malformed tool calls |
| `diablo_webhooks_total` | counter | `result` | GitHub deliveries |
| `diablo_index_jobs_total` | counter | `status` | Index jobs that ended |
| `diablo_push_to_searchable_seconds` | histogram | none | Seconds from a push job queued to searchable, 5 to 1800 s |
| `diablo_index_secret_skips_total` | counter | none | Files left out because they matched the secrets filter |
| `diablo_chat_requests_total` | counter | `outcome`, `kind` | Chat requests, web and voice |
| `diablo_first_token_seconds` | histogram | none | Seconds from the request to the first streamed token, 0.25 to 30 s |
| `diablo_answer_seconds` | histogram | none | Seconds from the request to the finished answer, 0.5 to 60 s |
| `diablo_retrieval_seconds` | histogram | none | Seconds spent retrieving context, 0.05 to 5 s. Not recorded for a blocked question, or for a calendar question the server answers alone |
| `diablo_tool_calls_total` | counter | `tool`, `result` | Tool calls, whether the router or the model asked for them |
| `diablo_llm_fallback_refused_total` | counter | none | Direct calls refused by the `FALLBACK_MAX_PER_MINUTE` cap |
| `diablo_build_info` | gauge | `version` | Always 1; the label is the deployed version (the commit's first 7 characters, from `GIT_SHA`) |

The seconds after a histogram are the range of its buckets. The label values:

| Metric | Label | Values |
|---|---|---|
| `diablo_http_*` | `route` | The route template such as `/v1/trace/{request_id}`, never the raw path; `unmatched` when no route matched |
| `diablo_http_requests_total` | `status` | The status code; `499` when the client dropped the request before a response started |
| `diablo_llm_calls_total` | `provider` | `gateway`, `direct` |
| `diablo_llm_calls_total` | `outcome` | `ok`, `error`; `rate_limited` for the gateway only |
| `diablo_model_output_total` | `outcome` | `prose`, `tool`, `tool_invalid` |
| `diablo_webhooks_total` | `result` | `queued`, `already_queued`, `duplicate`, `ignored`, `rejected` (a bad signature, no delivery id or an unreadable payload) |
| `diablo_index_jobs_total` | `status` | `done`, `failed`, `retry` |
| `diablo_chat_requests_total` | `outcome` | `ok`, `model_unavailable`, `model_busy`, `rate_limited`, `internal`, `cancelled`, `timeout` |
| `diablo_chat_requests_total` | `kind` | `answer`, `private`, `not_covered`, `off_topic`; `none` when the request failed |
| `diablo_tool_calls_total` | `tool` | `get_cp_profiles`, `list_my_repos`, `get_repo_activity`, `read_file`, `check_availability`, `book_meeting` |
| `diablo_tool_calls_total` | `result` | `ok`, `error` |

- `rate(...{status=~"5.."})` over `rate(...)` of `diablo_http_requests_total` is the error ratio.
- For how fast an answer starts, use `diablo_first_token_seconds` and not the HTTP duration.
- `timeout` is a voice turn that passed its deadline.
- `error` on a live tool means the outside site did not answer.

The two HTTP metrics are written by the request middleware, the same place that writes the access log line. So they cover every route including `/health`, `/ready`, the webhook and the static files (under the route `/assets`). The three chat timing histograms are filled from the timings the chat service already measures, when the reply is recorded.

No label holds a visitor id, an address, a raw path or any message text. The method label only takes the standard HTTP methods (anything else is `OTHER`), so a scanner cannot create new time series.

### Who may read `/metrics`

- **`ADMIN_KEY`,** at least 32 characters, opens `/metrics` and every `/admin` route. It is sent as `X-Admin-Key` or `Authorization: Bearer <ADMIN_KEY>`.
- **`METRICS_TOKEN`,** also 32 characters or more, opens `/metrics` and nothing else. It is sent as `Authorization: Bearer <METRICS_TOKEN>`. On `/admin` it is a 401, so Prometheus never holds a credential that can change anything. The prod compose file requires it.
- **With neither long enough,** `/metrics` answers 404.

All comparisons are constant time. On the public host name Caddy answers 404 for `/metrics` whatever the token, so only Prometheus, over the `monitor` network, reaches it.

## Backups and restore

- **What.** `scripts/backup.sh` dumps Diablo's Postgres with `pg_dump -Fc`, checks the file with `pg_restore --list`, and writes it with mode 600 to `/srv/backups/diablo/diablo-<UTC time>.dump`. Postgres holds the repo records, index jobs, webhook deliveries and traces.
- **When.** Cron on the VM at 03:30 for Diablo (03:15 for the gateway); the lines are in the gateway repo's `ops/crontab.example`, installed with `crontab`. `deploy.sh` also takes a dump tagged `pre-deploy` before a deploy that changes the migrations.
- **How long.** Daily dumps are kept 14 days, `pre-deploy` dumps 30. Every run adds a line to `/srv/backups/backups.log`, and the gateway's `BackupStale` alert fires when the newest good dump of either app is older than 26 hours.
- **A second copy on my Mac.** The gateway repo's `scripts/pull-backups.sh` copies the dumps of both apps and compares every checksum.
- **Qdrant** needs no dump: `scripts/first-index.sh` builds it again from GitHub. The first full index of 27 repos (1717 chunks) took a few minutes.
- **Restore test.** `scripts/restore-test.sh` restores the newest dump into a throwaway Postgres container that has no network, compares row counts with the live database, removes the container, and exits non-zero if something is wrong. I ran it on fresh dumps before the reboot of the server in December 2026.
  - `repos` and `index_jobs` may have fewer rows than live but not more. `traces` and `webhook_events` only have to be readable.
  - `--exact` wants equal counts, for use right after a backup.
- **Restore for real.** Try it first on a throwaway database.
  1. Stop the app: `docker compose stop diablo`.
  2. `docker compose exec -T postgres pg_restore -U diablo -d diablo --clean --if-exists < /srv/backups/diablo/<file>.dump`
  3. Start the app.

## Logs

The app writes one JSON object per line to stdout: `ts`, `level`, `logger`, `msg`, `request_id`, plus any extra fields. Read them with `docker compose logs diablo`. The level is `LOG_LEVEL` (default INFO).

Every request is one line. Requests to `/health`, `/ready` and `/metrics` are logged only when they fail or take a second or more, because they were most of the lines.

Every request gets a server-made id, returned as `X-Request-Id`. The same id goes to the gateway, so one request can be followed through both services:

```bash
docker compose logs diablo | grep <request id>
cd /srv/gateway && docker compose logs gateway | grep <request id>
```

- `/v1/trace/<request id>` shows what an answer used.
- If a caller sends its own id it is logged as `client_request_id`.
- The client address is not logged, only a salted hash of it goes to the gateway.

How long they are kept:

- The prod compose file uses the `json-file` driver with `max-size: 10m` and `max-file: 5` on every service, so a container keeps about 50 MB of logs and older lines are gone.
- Alloy also sends the lines to Loki, which keeps them for 3 days, also across deploys. The **Logs** dashboard in Grafana finds one request id in both apps.

## TLS

The gateway's Caddy gets and renews the certificates for both host names. If Diablo's site block is missing from it (for example after a failed `caddy-site.sh`), run `scripts/caddy-site.sh` on the server: it fills `caddy-sites/diablo.caddy.template`, runs `caddy validate`, reloads Caddy, and puts the old file back if either step fails.

## Memory limits

Each container has a `mem_limit` in `docker-compose.prod.yml`. The peaks are the highest working set Prometheus saw on the VM in the 4 days to 2026-12-26.

| Container | Limit | Measured peak |
|---|---|---|
| diablo | 5 GB | 2.34 GB |
| qdrant | 1 GB | 62 MB |
| postgres | 512 MB | 34 MB |

The limits are far above the peaks on purpose, so normal work does not reach them and a leak ends in its own container. Diablo has the most room because the index worker and the embedding model run inside it.

When a container reaches its limit, the kernel kills a process inside it, and Docker starts the container again (`restart: unless-stopped`) if its main process was the one killed. For Diablo that means that an answer that was running is lost, new requests wait in Caddy for a few seconds, and an index job that was running has to run again. The other containers keep running. Two alert rules in the gateway repo cover this for every container: `ContainerMemoryNearLimit` (above 90% of the limit for 10 minutes) and `ContainerOutOfMemory`.

## Disk and pruning

`deploy.sh` keeps the newest three images of the Diablo repository (and of the old local `diablo-app` name) plus the ones a rollback would use, then runs `docker image prune -f`. Dumps are pruned by `backup.sh`. Container logs are capped as above. When the disk fills anyway: `df -h`, `docker system df`, `docker images`, and remove what is old.

## Index, repos and voice

### Add a repo

New public repos [come in by themselves](TOOLS_AND_INDEXING.md#how-a-new-repo-gets-in). For any other, add it to `backend/repos.yaml` and run `rebuild`, or at runtime:

```bash
curl -X POST https://diablo-raghav.duckdns.org/admin/repos -H "X-Admin-Key: $ADMIN_KEY" -H 'content-type: application/json' -d '{"full_name":"owner/name"}'
```

Adding or enabling a repo queues one full index. Two commands for the app container (`docker compose exec diablo ...`):

- `python -m src.indexing.cli index-repo OWNER/NAME` indexes one repo at the head of its default branch and writes its row in Postgres.
- `python -m src.indexing.cli record-indexed` writes the rows of repos in `repos.yaml` that are in Qdrant but have none.

In `repos.yaml`, use `third_party_paths` for files that speak as or copy other people, and `own_work: true` for a fork that is my own project.

Eight repos are in `repos.yaml` and not in the pinned eval corpus (kyrosaga, Typeahead-System, Khaao, razor_pay-hackathon, CSES-BOOKMARKER, wisecow, llm-gateway, sasta-ollama). `rebuild` and `index-repo` index them, `index-corpus` never does.

### Rebuild the whole index

```bash
python -m src.indexing.cli rebuild          # load repos.yaml into Postgres, queue a full job per repo; the worker runs them
python -m src.indexing.cli rebuild --now    # run them in this process and wait
```

On the VM, `scripts/first-index.sh` runs `rebuild --now` inside the container and needs `GITHUB_TOKEN` in `.env`. Unchanged files are skipped by their blob sha, so a rebuild of an up-to-date index mostly makes GitHub calls. To start from empty, delete the collection in Qdrant first.

### Webhook

`backend/scripts/register_webhooks.py` creates the push webhook on every repo in `repos.yaml`, or updates an existing one with the current secret. GitHub never shows a stored secret, so this is also how to rotate it. Then it pings the webhook and prints GitHub's last response code.

- A ping GitHub did not get a 2xx for counts as failed, and the script exits 1.
- `--check` creates and changes nothing.
- It needs `GITHUB_TOKEN`, `GITHUB_WEBHOOK_SECRET` and `PUBLIC_URL`. The token has to be one that may manage webhooks. The one on the server is read-only and may not, so I run the script from my Mac.

### Voice

`backend/scripts/vapi_setup.py` (with `VAPI_API_KEY`, `VAPI_SECRET` and `PUBLIC_URL` set) creates the assistant, or updates it when `VAPI_ASSISTANT_ID` is set. It sets `model.url` = `PUBLIC_URL`, `X-Vapi-Secret` in the model headers, and recording off. The same `VAPI_SECRET` must be on the server. The voice line is experimental.

## Running it on a laptop

Docker with Compose is enough for the app. The tests and running the API outside Docker need Python 3.13, the chat UI needs Node 24.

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

The index step uses the pinned corpus of the eval (my repos at fixed commits, plus the indexed files of this checkout). `/ready` says not ready until the first file is in.

### API without Docker, and the UI dev server

```bash
docker compose up -d postgres qdrant mock-llm
cd backend
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
GATEWAY_URL=http://localhost:8300/v1 .venv/bin/uvicorn main:app --port 8200 --reload
# in a second terminal
cd chat-ui && npm install && npm run dev    # http://localhost:5175, proxied to 8200
```

For the real gateway use `GATEWAY_URL=http://localhost:8100/v1 GATEWAY_KEY=<diablo key>`. Add `QDRANT_COLLECTION=diablo_eval` to answer from the eval collection.

### Ports

Ports 8200, 5434, 6335 and 8300 move with `DIABLO_PORT`, `DIABLO_PG_PORT`, `DIABLO_QDRANT_PORT` and `DIABLO_MOCK_PORT`. `docker compose down` stops everything; add `-v` to drop the index too.
