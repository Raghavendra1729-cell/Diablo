# Operations

What I look at to know Diablo is fine, how its data is backed up, and what I do when something is wrong. How a version gets onto the VM is in [DEPLOYMENT.md](DEPLOYMENT.md). On the VM every command below runs in `/srv/diablo`, and `.env` there has `COMPOSE_FILE=docker-compose.prod.yml`, so a plain `docker compose` means the production file. Never run the dev `docker-compose.yml` on the VM.

## Monitoring

Prometheus and Grafana run in the gateway project, not in this one. Prometheus (15 days of data, bound to 127.0.0.1) scrapes the gateway and Diablo with bearer tokens. For Diablo it uses `METRICS_TOKEN`, which opens `/metrics` only. `scripts/deploy.sh` writes that token to the gateway's `monitoring/diablo_token` (mode 600, owner changed so the Prometheus image can read it) and restarts Prometheus so it reads it. The gateway's compose file mounts this repo's `monitoring/alerts.yml` and `monitoring/grafana/dashboards/` from `/srv/diablo` (`DIABLO_DIR`), so a change to either reaches the VM with the next deploy and a restart of Prometheus and Grafana; there is no manual copy.

I do not keep Prometheus or Grafana on a public port. To open Grafana from my Mac, tunnel to it:

```
ssh -L 3001:127.0.0.1:3001 <my login>@diablo-raghav.duckdns.org
```

and open http://localhost:3001. The same works for Prometheus on port 9090. Two dashboards are provisioned, "LLM gateway" and "Diablo". Each has a "Running version" panel from the `*_build_info` metric and shows a deploy annotation when the version changes. The Diablo dashboard has: chat requests per second by outcome, replies by kind, first token p50 and p95, answer time p50 and p95, retrieval p95, model calls by provider and outcome, fallbacks to the direct provider, tool calls, index jobs by status, push to searchable p95, webhooks by result, HTTP requests per second by route, the HTTP 5xx ratio, HTTP duration p50 and p95 by route (without the two streaming routes), and the running version.

### Alerts

`monitoring/alerts.yml` has eleven rules: `DiabloDown`, `ModelCallsFailing`, `ChatErrorRateHigh`, `SlowFirstToken` (p95 above 8 s), `GatewayFallingBack`, `DirectCapRefusing`, `IndexJobsFailing`, `PushSlowToSearchable`, `WebhooksRejected`, `HttpServerErrorsHigh` (more than 5% of all HTTP requests end in a 5xx for 10 minutes) and `HttpSlowRequests` (the p95 duration of a route that does not stream stays above 2 s for 10 minutes). Prometheus on the VM loads them next to the gateway's own rules. The thresholds are starting points I would tune after seeing real traffic.

Alertmanager runs in the gateway's monitoring stack, but it has no receiver, so an alert shows on its page and is not sent to me. That is a limit, and it is why I also have the outside check below.

### Outside check

The gateway repo has a scheduled workflow, `uptime.yml`, that every 30 minutes asks `/health` and `/ready` of both public host names, and warns 14 days before a certificate expires. GitHub emails me when a run fails. It is committed, but I have not seen a scheduled run, and GitHub pauses scheduled workflows after 60 days without activity in a repository.

### Metrics

`GET /metrics` is Prometheus text. Counters get a `_total` suffix and the histograms get `_bucket`, `_sum` and `_count`. Python process metrics (`process_*`, `python_*`) are in the output too.

| Metric | Type | Labels | What it tells you |
|---|---|---|---|
| `diablo_http_requests_total` | counter | `method`, `route` (the route template such as `/v1/trace/{request_id}`, never the raw path; `unmatched` when no route matched), `status` | Request rate and error rate for every endpoint, not only chat. `rate(...{status=~"5.."})` over `rate(...)` is the error ratio. A request the client dropped before any response started is `499`, not a 5xx. Graphed in "HTTP requests per second by route" and "HTTP 5xx ratio"; alert `HttpServerErrorsHigh` |
| `diablo_http_request_duration_seconds` | histogram | `method`, `route`, buckets 0.01 to 60 s | How long each endpoint takes. For the chat stream this is the whole stream, so use `diablo_first_token_seconds` for how fast an answer starts. Graphed in "HTTP duration p50 by route" and "HTTP duration p95 by route"; alert `HttpSlowRequests` (both leave out the two streaming routes) |
| `diablo_llm_calls_total` | counter | `provider` (`gateway` or `direct`), `outcome` (`ok`, `error`; `rate_limited` for the gateway only) | Model calls and how they ended |
| `diablo_llm_fallback_total` | counter | none | Calls sent to the direct provider. With no gateway this counts every call |
| `diablo_model_output_total` | counter | `outcome` (`prose`, `tool`, `tool_invalid`) | What the model returned. A rise in `tool_invalid` means malformed tool calls |
| `diablo_webhooks_total` | counter | `result` (`queued`, `already_queued`, `duplicate`, `ignored`, `rejected`) | GitHub deliveries. `rejected` is a bad signature or a missing delivery id |
| `diablo_index_jobs_total` | counter | `status` (`done`, `failed`, `retry`) | Index jobs that ended |
| `diablo_push_to_searchable_seconds` | histogram | none, buckets 5 to 1800 s | Seconds from a push job queued to searchable |
| `diablo_index_secret_skips_total` | counter | none | Files left out because they matched the secrets filter |
| `diablo_chat_requests_total` | counter | `outcome` (`ok`, or the error code: `model_unavailable`, `model_busy`, `rate_limited`, `internal`, `cancelled`, and `timeout` for a voice turn that passed its deadline), `kind` (`answer`, `private`, `not_covered`, `off_topic`; `none` when the request failed) | Chat requests, web and voice |
| `diablo_first_token_seconds` | histogram | none, buckets 0.25 to 30 s | Seconds from the request to the first streamed token |
| `diablo_answer_seconds` | histogram | none, buckets 0.5 to 60 s | Seconds from the request to the finished answer |
| `diablo_retrieval_seconds` | histogram | none, buckets 0.05 to 5 s | Seconds spent retrieving context (not recorded for a blocked question) |
| `diablo_tool_calls_total` | counter | `tool` (`get_cp_profiles`, `list_my_repos`, `get_repo_activity`, `read_file`, `check_availability`, `book_meeting`), `result` (`ok`, `error`) | Tool calls, whether the router or the model asked for them. `error` on a live tool means the outside site did not answer |
| `diablo_llm_fallback_refused_total` | counter | none | Direct calls refused by the `FALLBACK_MAX_PER_MINUTE` cap |
| `diablo_build_info` | gauge | `version` | Always 1; the label is the deployed version (the commit's first 7 characters, from `GIT_SHA`) |

The two HTTP metrics are written by the request middleware, the same place that writes the access log line, so they cover every route including `/health`, `/ready`, the webhook and the static files (under the route `/assets`). The three chat timing histograms are filled from the timings the chat service already measures, when the reply is recorded. No label holds a visitor id, an address, a raw path or any message text, and the method label only takes the standard HTTP methods (anything else is `OTHER`), so a scanner cannot create new time series.

Which metric answers which question:

| Question | Metric |
|---|---|
| Is the service up, and which commit is running? | `up{job="diablo"}`, `diablo_build_info` |
| How many requests, and how many fail? | `diablo_http_requests_total` by `status`; for chat, `diablo_chat_requests_total` by `outcome` |
| How slow is it? | `diablo_http_request_duration_seconds` by `route`; for chat, `diablo_first_token_seconds` and `diablo_answer_seconds` |
| Is the slow part search or the model? | `diablo_retrieval_seconds` against `diablo_first_token_seconds` |
| Is the model path healthy? | `diablo_llm_calls_total` by `outcome`, `diablo_llm_fallback_total`, `diablo_llm_fallback_refused_total` |
| Do the live tools and booking work? | `diablo_tool_calls_total` by `tool` and `result` |
| Is the index keeping up with pushes? | `diablo_index_jobs_total` by `status`, `diablo_push_to_searchable_seconds`, `diablo_webhooks_total` by `result` |

Not measured: a per-channel split of requests (web or voice), model token counts, and the cost of a call. A request cancelled by the visitor is counted as `cancelled` but has no timing. The `ChatErrorRateHigh` alert leaves out `cancelled` and `rate_limited`, because a visitor pressing stop or hitting the limit is not a fault of the server.

### Who may read `/metrics`

`/metrics` and every `/admin` route need `ADMIN_KEY` of at least 32 characters, sent as `X-Admin-Key` or `Authorization: Bearer <ADMIN_KEY>`. `/metrics` also takes `Authorization: Bearer <METRICS_TOKEN>` when that token (also 32 characters or more) is set; it is accepted by `/metrics` and by nothing else, and on `/admin` it is a 401, so Prometheus never holds a credential that can change anything. All comparisons are constant time. With neither long enough, `/metrics` answers 404. The prod compose file requires `METRICS_TOKEN`. On the public host name Caddy answers 404 for `/metrics` whatever the token, so only Prometheus, over the `monitor` network, reaches it.

Diablo's app can also reach Prometheus's web API on the `monitor` network. It holds metrics only, the API is read-only (no compose file starts Prometheus with `--web.enable-lifecycle` or `--web.enable-admin-api`), and I accepted that because the alternative was a proxy or a host port in front of Prometheus.

### Health and status endpoints

| Endpoint | Auth | For |
|---|---|---|
| `GET /health` | none | The process is up. The Dockerfile and compose health checks use it. It checks nothing else |
| `GET /ready` | none | 200 only when Qdrant has the collection with at least one chunk and Postgres answers. 503 otherwise, with `checks` and `features` in the body |
| `GET /v1/status` | none | `version` (the deployed commit), index freshness, latest eval numbers, first-token and total latency p50 and p95, gateway state, `fallbacks_24h`, `errors_24h`, features |
| `GET /v1/index/status` | none | Per-repo indexed sha and time, job counts, chunk count |
| `GET /admin/jobs?status=failed` | `X-Admin-Key` | The last 100 index jobs with the error text. Retry with `POST /admin/jobs/{id}/retry` |

### Any other Prometheus

`monitoring/prometheus.yml` is for a Prometheus that can reach the app as `diablo:8200`, with the token at `/etc/prometheus/metrics_token`. It is not what runs on the VM. Example, on a Docker network that has the app:

```
docker run -d --name diablo-prometheus -p 127.0.0.1:9091:9090 --network monitor \
  -v $PWD/monitoring/prometheus.yml:/etc/prometheus/prometheus.yml:ro \
  -v $PWD/monitoring/alerts.yml:/etc/prometheus/alerts.yml:ro \
  -v $PWD/monitoring/metrics_token:/etc/prometheus/metrics_token:ro \
  prom/prometheus
```

`monitoring/metrics_token` holds only the `METRICS_TOKEN` value, mode 600; it is listed in `.gitignore`. In Grafana, add a Prometheus data source with uid `prometheus`, then import `monitoring/grafana/dashboards/diablo.json`.

## Backups and restore

- **What.** `scripts/backup.sh` dumps Diablo's Postgres with `pg_dump -Fc`, checks the file with `pg_restore --list`, and writes it with mode 600 to `/srv/backups/diablo/diablo-<UTC time>.dump`. Postgres holds the repo records, index jobs, webhook deliveries and traces.
- **When.** Cron on the VM at 03:30 for Diablo (03:15 for the gateway); the lines are in the gateway repo's `ops/crontab.example`, installed with `crontab`. `deploy.sh` also takes a dump tagged `pre-deploy` before a deploy that changes the migrations.
- **How long.** Daily dumps are kept 14 days, `pre-deploy` dumps 30. Every run adds a line (UTC time, app, file, OK or FAILED, size or error) to `/srv/backups/backups.log`. Cron mails nothing, so I check that log.
- **Watched.** After a good dump the script writes the time and the size to `/srv/backups/metrics/backup_diablo.prom`. node_exporter in the gateway's monitoring stack reads that folder, so Prometheus has `backup_last_success_timestamp_seconds{app="diablo"}` and `backup_last_size_bytes{app="diablo"}`, and the gateway's `BackupStale` rule fires for any app whose newest good dump is older than 26 hours.
- **Where.** On the same VM. If the VM is lost, so are the dumps, unless I have copied them. Copying is manual: from my Mac, `rsync -av <my login>@diablo-raghav.duckdns.org:/srv/backups/ ~/vm-backups/`. This is a limit.
- **Qdrant is not backed up.** It is rebuilt from GitHub and from `backend/data/` with `scripts/first-index.sh`. The first full index of 27 repos (1717 chunks) finished in a few minutes; I did not time it exactly.
- **Restore test.** `scripts/restore-test.sh` restores the newest dump into a throwaway Postgres container that has no network, compares row counts with the live database, removes the container, and exits non-zero if something is wrong. `repos` and `index_jobs` may have fewer rows than live but not more; `traces` and `webhook_events` only have to be readable; `--exact` wants equal counts, for use right after a backup. I ran it on the VM on 2026-12-16 and it passed: `repos` 27 rows, `index_jobs` 30 rows.
- **Restore for real.** Stop the app (`docker compose stop diablo`), then `docker compose exec -T postgres pg_restore -U diablo -d diablo --clean --if-exists < /srv/backups/diablo/<file>.dump`, then start the app. Try it first on a throwaway database. I have run the restore test, not this full restore into the live database.

## Logs

The app writes one JSON object per line to stdout: `ts`, `level`, `logger`, `msg`, `request_id`, plus any extra fields. Requests to `/health`, `/ready` and `/metrics` are logged only when they fail or take a second or more, because they were most of the lines. Read them with `docker compose logs diablo`. Every request gets a server-made id, returned as `X-Request-Id`. The same id goes to the gateway, so one request can be followed through both services:

```
docker compose logs diablo | grep <request id>
cd /srv/gateway && docker compose logs gateway | grep <request id>
```

`/v1/trace/<request id>` shows what an answer used. If a caller sends its own id it is logged as `client_request_id`. The client address is not logged, only a salted hash of it goes to the gateway. The level is `LOG_LEVEL` (default INFO). The prod compose file uses the `json-file` driver with `max-size: 10m` and `max-file: 5` on every service, so a container keeps about 50 MB of logs and older lines are gone. Nothing ships them anywhere.

## TLS

Caddy gets and renews the Let's Encrypt certificates for both host names and keeps them in a Docker volume. They are valid until 2027-03-16 and Caddy renews about 30 days before that. I have not seen a renewal. The outside check above warns 14 days before expiry. If Diablo's site block is missing from Caddy (for example after a failed `caddy-site.sh`), run `scripts/caddy-site.sh` on the VM: it fills `caddy-sites/diablo.caddy.template`, runs `caddy validate`, reloads Caddy, and puts the old file back if either step fails.

## Memory limits

Each container has a `mem_limit` in `docker-compose.prod.yml`. The peaks are the highest working set Prometheus saw on the VM in the 4 days to 2026-12-26.

| Container | Limit | Measured peak |
|---|---|---|
| diablo | 5 GB | 2.34 GB |
| qdrant | 1 GB | 62 MB |
| postgres | 512 MB | 34 MB |

The limits are not tuned to the peaks. They only have to be high enough that normal work never reaches them. Diablo has the most room because the index worker and the embedding model run inside it, and a full rebuild may need more than those four days showed. The VM has 11.9 GB. Diablo's limits add up to 6.5 GB and the gateway stack's to about 4.6 GB, so even with every container at its limit there is a little left for the system.

When a container reaches its limit, the kernel kills a process inside it, and Docker starts the container again (`restart: unless-stopped`) if its main process was the one killed. For Diablo that is a few seconds of failed requests, and an index job that was running has to run again. The other containers keep running. Two alert rules in the gateway repo cover this for every container: `ContainerMemoryNearLimit` (above 90% of the limit for 10 minutes) and `ContainerOutOfMemory`. I have not hit a limit on purpose to watch it happen.

## Disk and pruning

`deploy.sh` keeps the newest three images of the Diablo repository (and of the old local `diablo-app` name) plus the ones a rollback would use, then runs `docker image prune -f`. Dumps are pruned by `backup.sh`. Container logs are capped as above. When the disk fills anyway: `df -h`, `docker system df`, `docker images`, and remove what is old. The last check showed 12 GB used of 48 GB.

## Index, repos and voice

**Add a repo.** Add it to `backend/repos.yaml` and run `rebuild`, or at runtime:

```
curl -X POST https://diablo-raghav.duckdns.org/admin/repos -H "X-Admin-Key: $ADMIN_KEY" -H 'content-type: application/json' -d '{"full_name":"owner/name"}'
```

Adding or enabling a repo queues one full index. In the app container (`docker compose exec diablo ...`), `python -m src.indexing.cli index-repo OWNER/NAME` indexes one repo at the head of its default branch and writes its row in Postgres, and `record-indexed` writes the rows of repos in `repos.yaml` that are in Qdrant but have none. Seven repos are in `repos.yaml` and not in the pinned eval corpus (kyrosaga, Typeahead-System, Khaao, razor_pay-hackathon, CSES-BOOKMARKER, llm-gateway, sasta-ollama); `rebuild` and `index-repo` index them, `index-corpus` never does. Use `third_party_paths` in `repos.yaml` for files that speak as or copy other people, and `own_work: true` for a fork that is my own project.

**Rebuild the whole index.**

```
python -m src.indexing.cli rebuild          # load repos.yaml into Postgres, queue a full job per repo; the worker runs them
python -m src.indexing.cli rebuild --now    # run them in this process and wait
```

On the VM, `scripts/first-index.sh` runs `rebuild --now` inside the container and needs `GITHUB_TOKEN` in `.env`. Unchanged files are skipped by their blob sha, so a rebuild of an up-to-date index mostly makes GitHub calls. To start from empty, delete the collection in Qdrant first.

**Webhook.** `backend/scripts/register_webhooks.py` creates the push webhook on every repo in `repos.yaml`, or updates an existing one with the current secret (GitHub never shows a stored secret, so this is also how to rotate it), pings it and prints GitHub's last response code. A ping GitHub did not get a 2xx for counts as failed and the script exits 1. `--check` creates and changes nothing. It needs `GITHUB_TOKEN` (here one that may manage webhooks, not the read-only one the server uses), `GITHUB_WEBHOOK_SECRET` and `PUBLIC_URL`. I ran it from my machine on 2026-12-17 to register push webhooks on every indexed repo; unit tests also run it against a fake GitHub.

**Voice.** `backend/scripts/vapi_setup.py` (with `VAPI_API_KEY`, `VAPI_SECRET` and `PUBLIC_URL` set) creates the assistant, or updates it when `VAPI_ASSISTANT_ID` is set, with `model.url` = `PUBLIC_URL`, `X-Vapi-Secret` in the model headers and recording off. The same `VAPI_SECRET` must be on the server. I ran it against the live site and attached the assistant to the Vapi number. I have not made a real phone call or Vapi web call.

**Re-index one notes file.** `index-corpus` re-reads every file under `backend/data/` and deletes points of files that are gone. To pick up an edit to one note without touching the rest, I write that one file with the indexer's own steps (`_local_run`, then `_write_file` for the path) from a short script with `QDRANT_COLLECTION` set, and check the point count before and after. It replaces that file's chunks and deletes nothing else.

## When something is wrong

| Symptom | Check | Fix |
|---|---|---|
| Site does not load | `curl -I https://diablo-raghav.duckdns.org/health`; `docker compose ps`; `docker compose logs --tail 100 diablo` | If the app is restarting, read the log. If Caddy lacks the site, `scripts/caddy-site.sh` |
| A deploy run is red | The run's log; `ssh ... status`; `/srv/deploy/deploys.log` | Exit 1 means it already rolled back. Fix the cause and push again. Exit 3 means refused with nothing touched: read the message (pull failed, wrong image, older commit). Exit 4 means the new version is running and was not rolled back, but the Caddy site or the proxy check failed: fix that, run `scripts/caddy-site.sh`, and check the public URL. Exit 2: see "If a rollback fails" in [DEPLOYMENT.md](DEPLOYMENT.md#deploy-and-roll-back-by-hand) |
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
| Prometheus shows the Diablo target down | The Prometheus page, Status, Targets; `/srv/gateway/monitoring/diablo_token` | The token file must have been written by the last Diablo deploy and match `METRICS_TOKEN`. Run a deploy, or fix the file's owner (the Prometheus image reads it as user 65534) and restart Prometheus |
| `docker compose up` started the wrong stack | `docker compose ps` shows `diablo-dev` or the wrong project | `COMPOSE_FILE=docker-compose.prod.yml` must be in `/srv/diablo/.env`. Stop the wrong stack. The dev compose project is called `diablo-dev`, so its volumes (`diablo-dev_diablo_pg`) are separate from the production ones (`diablo_prod_pg`, `diablo_prod_qdrant`) |
| Disk full | `df -h`, `docker system df` | See "Disk and pruning" |

## Rebuilding the VM from scratch

1. Create the VM and point both host names at it ([DEPLOYMENT.md](DEPLOYMENT.md#set-up-the-vm-from-nothing)), set up the gateway first, then this repo's `scripts/vm-setup.sh`.
2. Put `.env` back (the secrets are not in git; the file on the old VM is the only copy unless I saved it elsewhere) and install `vm-deploy` and the deploy keys.
3. Deploy by hand with `--allow-empty-index`, then run `scripts/first-index.sh`. Qdrant comes back from GitHub.
4. If I have a copy of a dump, restore it into the new Postgres (the restore command above). Without a copy, the first index refills the repo records from `repos.yaml`; the job history, traces and webhook delivery ids are lost.
5. Install the cron lines, then check `/health`, `/ready` and `/v1/status` on the public host name.

I have not rebuilt the VM from nothing as a drill; this is what the scripts do, in order.
