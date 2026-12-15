# Deploy and monitor

This is the one page for putting Diablo on the internet and watching it. Nothing here has run against a real host yet: the deploy workflow has never run, CI has never run, and no Prometheus or Grafana file ships in the repo. Where something is not in the repo yet, I say so and give the exact text to add.

The settings table is in [RUNBOOK.md](RUNBOOK.md#settings-and-secrets). The endpoints are in [API.md](API.md).

## 1. Before you deploy

### Accounts and secrets

| Item | What it is | How to get it |
|---|---|---|
| Hosted Qdrant | `QDRANT_URL`, `QDRANT_API_KEY` | Qdrant Cloud |
| Hosted Postgres | `DATABASE_URL` | Any hosted Postgres |
| `HF_TOKEN` | The direct model path, and the token the deploy workflow uses to push to the Space (a separate secret, in the GitHub `production` environment) | huggingface.co settings |
| `VISITOR_ID_SALT` | Salt for the hashed visitor id. The code warns at start if it is still the default | `openssl rand -hex 32` |
| `ADMIN_KEY` | Opens `/admin` and `/metrics`. At least 32 characters, or both are off (404) | `openssl rand -hex 32` |
| `ALLOWED_ORIGINS` | Empty when the UI and API share an origin, which is the Space (the backend serves the built UI). Otherwise the exact page origin, no path, never `*` | Not random |
| `TRUST_PROXY` | `true` on the Space, `false` locally | Not random |
| `CAL_API_KEY`, `CAL_EVENT_TYPE_ID` | Optional. Booking is on only when the key is set and the id is a number | Cal.com |
| `VAPI_SECRET` | Voice auth. Without it voice answers 401 | `openssl rand -hex 32` |
| `GITHUB_TOKEN` | Optional. 5000 GitHub requests an hour instead of 60. Fine-grained, public repo read only | GitHub settings |
| `GITHUB_WEBHOOK_SECRET` | Webhook signature. Empty turns webhooks off | `openssl rand -hex 32`; the same value goes in the GitHub webhook |
| `GATEWAY_URL`, `GATEWAY_KEY` | Only for a hosted gateway, see below | The gateway's admin |

Never commit `.env`. Do not paste a key into an issue or a log.

### Fill the hosted Qdrant first

The deploy checks `/ready`, and `/ready` fails on an empty collection. So fill it before the first deploy, from `backend/`, with the same `QDRANT_URL`, `QDRANT_API_KEY` and `DATABASE_URL` the Space will use:

```
python -m src.indexing.cli rebuild --now    # head of every repo in repos.yaml, rows recorded in Postgres
```

`rebuild --now` makes one more GitHub call per repo than `index-corpus` (to find the head), so set `GITHUB_TOKEN` or it can run past the 60 an hour. The quickest first fill is the pinned eval corpus, which needs no token:

```
python -m src.indexing.cli index-corpus eval/corpus.yaml
```

The five repos that are in `repos.yaml` and not in `eval/corpus.yaml` (kyrosaga, Typeahead-System, Khaao, razor_pay-hackathon, CSES-BOOKMARKER) are only indexed by `rebuild` or `index-repo`. How long a full fill takes is not measured.

### Two ways to reach a model

1. **Through a hosted gateway.** Set `GATEWAY_URL` and `GATEWAY_KEY`. If the gateway is down and `HF_TOKEN` is set, Diablo calls the Hugging Face router directly, under a cap.
2. **Direct only.** Set `GATEWAY_URL` empty (unset means `http://localhost:8100/v1`, not off) and set `HF_TOKEN`. Every call goes to the Hugging Face router. The gateway is not hosted today, so this is what the Space uses.

Rate limiting lives in the gateway: the per-visitor and budget limits, and the `rate_limited` errors the visitor sees, all come from it. A direct-only deployment has none of that. It has one global cap, `FALLBACK_MAX_PER_MINUTE` (default 20), counted per process over a rolling minute. It does not know who is asking. One visitor can use the whole cap and everyone else then gets `model_unavailable` until the minute passes. It also restarts at zero when the process restarts. It is a protection for the token, not a fair share between visitors.

## 2. Image and dependency scan with Trivy

### What CI does

`.github/workflows/ci.yml` has a `docker` job. It builds the image as `diablo:ci` and then runs `aquasecurity/trivy-action` on it, pinned by commit, with `severity: CRITICAL,HIGH`, `ignore-unfixed: true`, `trivyignores: .trivyignore` and `exit-code: "1"`. So a fixable HIGH or CRITICAL finding in the image fails CI, and the deploy workflow only starts after CI passes.

That scan covers the image only. Nothing scans the source tree or the Dockerfile and Compose files yet (not in the repo yet); run those by hand, below. CI has not run yet because nothing is pushed.

### Run it locally

Trivy is installed on this machine. It is not light, so run it when nothing else heavy is running.

```
docker build -t diablo:local --build-arg GIT_SHA=$(git rev-parse --short HEAD) .
trivy image --severity HIGH,CRITICAL --ignore-unfixed diablo:local
trivy fs --severity HIGH,CRITICAL .        # Python (requirements*.txt) and npm (package-lock.json) dependencies
trivy config .                              # Dockerfile, Compose files, workflows
```

### What to do with a finding

1. Fix it: bump the base image (`python:3.13-slim`, `node:20`), or the dependency in `backend/requirements.txt` or `chat-ui/package-lock.json`, then rebuild and scan again.
2. If it cannot be fixed or does not apply, add the id to `.trivyignore` with a comment that says why and the date. The file already has one entry written that way. Example shape:

```
# 2026-12-15: <why it does not apply here, or what is waiting on an upstream fix>
CVE-XXXX-XXXXX
```

Review the file now and then. An old entry may have a fix by now.

## 3. Metrics endpoint

`GET /metrics` is Prometheus text. Counters get a `_total` suffix and the histogram gets `_bucket`, `_sum` and `_count`.

| Metric | Type | Labels | What it tells you |
|---|---|---|---|
| `diablo_llm_calls_total` | counter | `provider` (`gateway` or `direct`), `outcome` (`ok`, `error`; `rate_limited` for the gateway only) | Model calls and how they ended. The gateway-versus-direct split and the error share |
| `diablo_llm_fallback_total` | counter | none | Calls sent to the direct provider. With no gateway this counts every call |
| `diablo_model_output_total` | counter | `outcome` (`prose`, `tool`, `tool_invalid`) | What the model returned. A rise in `tool_invalid` means malformed tool calls |
| `diablo_webhooks_total` | counter | `result` (`queued`, `already_queued`, `duplicate`, `ignored`, `rejected`) | GitHub deliveries. `rejected` is a bad signature or a missing delivery id |
| `diablo_index_jobs_total` | counter | `status` (`done`, `failed`, `retry`) | Index jobs that ended |
| `diablo_push_to_searchable_seconds` | histogram | none, buckets 5 to 1800 s | Seconds from a push job queued to searchable |
| `diablo_index_secret_skips_total` | counter | none | Files left out because they matched the secrets filter |

Python process metrics from `prometheus_client` (`process_*`, `python_*`) are in the output too.

Not measured at all (not in the repo yet): requests per outcome, time to first token, retrieval time, and refusals by kind. The chat service does record `latency_ms` (`retrieve`, `first_token`, `total`) and `kind` in each `done` event, and `/v1/status` shows first-token and total p50 and p95 from the database. To get them as metrics, add to `backend/src/services/chat_service.py` next to `MODEL_OUTPUT`, and observe them where the `done` event is built:

```python
from prometheus_client import Counter, Histogram

CHAT_DONE = Counter("diablo_chat_done", "Finished chat replies by kind", ["kind"])
FIRST_TOKEN = Histogram("diablo_first_token_seconds", "Seconds to the first streamed token",
                        buckets=(0.5, 1, 2, 4, 8, 16, 30))
RETRIEVE = Histogram("diablo_retrieve_seconds", "Seconds to retrieve context",
                     buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5))
# at the done event:  CHAT_DONE.labels(kind).inc();  FIRST_TOKEN.observe(first_token_ms / 1000);  RETRIEVE.observe(retrieve_ms / 1000)
```

The panels and alerts below that use these names are marked.

### Protection

`/metrics` and every `/admin` route need `ADMIN_KEY` of at least 32 characters, sent as the header `X-Admin-Key`. If `ADMIN_KEY` is empty or shorter, they answer 404. With the key set, a missing or wrong key gets 401.

### Other health and status endpoints

| Endpoint | Auth | For |
|---|---|---|
| `GET /health` | none | The process is up. The Dockerfile healthcheck and the keep-alive workflow use it. It checks nothing else |
| `GET /ready` | none | 200 only when Qdrant has the collection with at least one chunk and Postgres answers. 503 otherwise, with `checks` and `features` in the body. The deploy workflow uses it |
| `GET /v1/status` | none | `version` (the deployed sha), index freshness, latest eval numbers, first-token and total latency p50 and p95, gateway state, `fallbacks_24h`, `errors_24h`, features. The deploy workflow polls the version |
| `GET /v1/index/status` | none | Per-repo indexed sha and time, job counts (`queued`, `running`, `failed`), chunk count |
| `GET /admin/jobs?status=failed` | `X-Admin-Key` | The last 100 index jobs with the error text. Retry with `POST /admin/jobs/{id}/retry` |

## 4. Prometheus

A Hugging Face Space runs one container and cannot run a Prometheus sidecar. So Prometheus runs somewhere else (my laptop, a small VM) and scrapes the public `/metrics` over HTTPS with the key. Nothing in the repo does this yet.

`prometheus/prometheus.yml` (not in the repo yet). One catch first:

Prometheus cannot send a custom header from a file, only `Authorization`. `/metrics` reads `X-Admin-Key`, so a plain scrape job cannot authenticate. The two honest options:

1. Put a tiny reverse proxy in front of Prometheus that adds `X-Admin-Key` from a file (an nginx container with `proxy_set_header X-Admin-Key ...` and `proxy_pass https://<space host>`), and scrape the proxy.
2. Add a second accepted header in `require_admin` in `backend/src/api/admin.py` so that `Authorization: Bearer <key>` also works, then use `authorization: {credentials_file: /etc/prometheus/admin_key}`.

I would take option 2, since it is a few lines and then the job is complete. The scrape file, with `alerts.yml` loaded:

```yaml
global:
  scrape_interval: 15s
rule_files:
  - /etc/prometheus/alerts.yml
scrape_configs:
  - job_name: diablo
    scrape_interval: 15s
    scheme: https
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/admin_key   # a file holding only the ADMIN_KEY value
    static_configs:
      - targets: ["raghav-1729-diablo-ai-agent.hf.space"]
```

The option 2 change is not in the repo yet. Until it is, use option 1. Do not put the key in the YAML itself, and keep the file out of git.

### Compose override

`docker-compose.monitoring.yml` (not in the repo yet), used with `docker compose -f docker-compose.monitoring.yml up -d` on the machine that watches the Space:

```yaml
services:
  prometheus:
    image: prom/prometheus:latest
    command: ["--config.file=/etc/prometheus/prometheus.yml"]
    volumes:
      - ./prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro
      - ./prometheus/alerts.yml:/etc/prometheus/alerts.yml:ro
      - ./prometheus/admin_key:/etc/prometheus/admin_key:ro
      - prometheus_data:/prometheus
    ports:
      - "127.0.0.1:9090:9090"
volumes:
  prometheus_data:
```

If instead you run it next to the repo's own Compose stack on a VM, use `-f docker-compose.yml -f docker-compose.monitoring.yml` and the target is `api:7860` with `scheme: http`. Pin the image to a version once you pick one.

### Alert rules

`prometheus/alerts.yml` (not in the repo yet). The thresholds are starting points I would tune after seeing real traffic.

```yaml
groups:
  - name: diablo
    rules:
      - alert: DiabloDown
        expr: up{job="diablo"} == 0
        for: 5m
        annotations:
          summary: Metrics cannot be scraped (service down, asleep, or the key is wrong)

      - alert: ModelCallsFailing
        expr: |
          sum(rate(diablo_llm_calls_total{outcome="error"}[10m]))
            / sum(rate(diablo_llm_calls_total[10m])) > 0.2
        for: 10m
        annotations:
          summary: More than a fifth of model calls fail. Visitors see model_unavailable

      - alert: GatewayFallingBack
        expr: increase(diablo_llm_fallback_total[15m]) > 0
        annotations:
          summary: Calls are going to the direct provider. Expected when there is no gateway; with one it means the gateway is down, and the per-minute cap now applies

      - alert: IndexJobsFailing
        expr: increase(diablo_index_jobs_total{status="failed"}[1h]) > 0
        annotations:
          summary: A job used up its attempts. New pushes are not searchable; see /admin/jobs?status=failed

      - alert: PushSlowToSearchable
        expr: |
          histogram_quantile(0.95, sum by (le) (rate(diablo_push_to_searchable_seconds_bucket[1h]))) > 300
        for: 30m
        annotations:
          summary: Pushes take longer than 5 minutes to become searchable

      - alert: WebhooksRejected
        expr: increase(diablo_webhooks_total{result="rejected"}[1h]) > 0
        annotations:
          summary: Bad signature on a delivery. The secret differs between GitHub and the server
```

`ModelCallsFailing` is the only error-rate alert I can build now, and it counts model calls, not chat requests. A call blocked by the direct cap is not counted in `diablo_llm_calls_total`, so a cap hit shows only in `/v1/status` `errors_24h` and the logs. With the histogram added above, a first-token alert would be:

```yaml
      - alert: SlowFirstToken   # needs diablo_first_token_seconds (not in the repo yet)
        expr: histogram_quantile(0.95, sum by (le) (rate(diablo_first_token_seconds_bucket[10m]))) > 8
        for: 10m
        annotations:
          summary: The p95 time to the first token is high; the model server is slow
```

## 5. Grafana

Add it to the same monitoring file (not in the repo yet):

```yaml
  grafana:
    image: grafana/grafana:latest
    environment:
      GF_SECURITY_ADMIN_PASSWORD__FILE: /run/secrets/grafana_admin
      GF_USERS_ALLOW_SIGN_UP: "false"
    secrets:
      - grafana_admin
    volumes:
      - grafana_data:/var/lib/grafana
    ports:
      - "127.0.0.1:3000:3000"
    depends_on:
      - prometheus
secrets:
  grafana_admin:
    file: ./grafana/admin_password
```

(and `grafana_data:` under `volumes:`). Data source: Connections, Data sources, Add, Prometheus, URL `http://prometheus:9090`, Save and test.

No dashboard JSON ships in the repo. Build these panels by hand, then export the dashboard JSON and commit it.

| Panel | PromQL |
|---|---|
| Model calls by outcome | `sum by (outcome) (rate(diablo_llm_calls_total[5m]))` |
| Gateway vs direct calls | `sum by (provider) (rate(diablo_llm_calls_total[5m]))` |
| Model error share | `sum(rate(diablo_llm_calls_total{outcome="error"}[5m])) / sum(rate(diablo_llm_calls_total[5m]))` |
| Fallbacks per hour | `increase(diablo_llm_fallback_total[1h])` |
| Model output kind | `sum by (outcome) (rate(diablo_model_output_total[15m]))` |
| Index jobs by status | `sum by (status) (increase(diablo_index_jobs_total[1h]))` |
| Push to searchable, p95 | `histogram_quantile(0.95, sum by (le) (rate(diablo_push_to_searchable_seconds_bucket[1h])))` |
| Webhooks by result | `sum by (result) (increase(diablo_webhooks_total[1h]))` |

These need the histograms and counter from section 3 (not in the repo yet), so I left them out of the table until they exist:

- Chat replies by kind (`answer`, `private`, `not_covered`, `off_topic`): `sum by (kind) (rate(diablo_chat_done_total[5m]))`. This is also the refusals-by-kind panel.
- First token, p50 and p95: `histogram_quantile(0.95, sum by (le) (rate(diablo_first_token_seconds_bucket[5m])))`
- Retrieval, p95: `histogram_quantile(0.95, sum by (le) (rate(diablo_retrieve_seconds_bucket[5m])))`

Neither Prometheus nor Grafana may face the internet without auth. The snippets bind to 127.0.0.1 on purpose. To reach them from elsewhere, use an SSH tunnel or a reverse proxy with a login.

## 6. Deploy steps

### To the Hugging Face Space

`.github/workflows/deploy.yml` pushes to the Hugging Face Space on manual dispatch, or after CI passes on a push to this repo's `main` (never for pull requests). It writes the short sha to `backend/VERSION`, waits until `/v1/status` reports that version, checks `/ready`, and pushes the previous version back if not. One-time setup on GitHub:

1. Settings, Environments: create `production`. Add the secret `HF_TOKEN` there (not as a repo secret), and add yourself as a required reviewer if you want to approve each deploy.
2. Settings, Variables: add `HF_SPACE` (for example `raghav-1729/diablo-ai-agent`).
3. On the Space, set the secrets from the settings table. The gateway is not hosted, so set `GATEWAY_URL` empty and `HF_TOKEN` (unset, `GATEWAY_URL` means `localhost:8100`); set `VISITOR_ID_SALT`, `TRUST_PROXY=true`, and `QDRANT_URL`, `QDRANT_API_KEY` and `DATABASE_URL` for a hosted Qdrant and Postgres. Fill that Qdrant before the first deploy (`rebuild --now` with the same `QDRANT_URL` and `DATABASE_URL`): the deploy checks `/ready`, which fails on an empty collection. Also set `ADMIN_KEY` if you want `/metrics` and `/admin`.
4. After the first deploy, check the client address once. Diablo does not log it; it sends a hash of it to the gateway as the `user` field. Send two chat requests from a known IP and one from another network, then look at the visitor ids in the gateway: the first two must match and the third must differ. The Space proxy chain decides what `X-Forwarded-For` holds, and `TRUST_PROXY=true` is only right if its rightmost public address is the visitor's. (With no gateway there is nowhere to see the ids, so I do not have a way to check this in a direct-only setup.)

Then run the Deploy workflow from the Actions tab, or push to `main`. `README.md` already has the Space front matter (`sdk: docker`, `app_port: 7860`), and the container listens on 7860 with one gunicorn worker.

`.github/workflows/keep-alive.yml` requests the Space's `/health` once a day.

This workflow has not been run yet, so this version is not deployed.

### On a plain VM with the Compose files

`docker-compose.yml` runs Postgres, Qdrant, the mock model and the API with the UI. It is built for my laptop, not the internet:

- Postgres has the password `diablo`, and Postgres and Qdrant ports are published on all interfaces.
- The API's model is the mock model, which only returns canned text.
- `docker-compose.connected.yml` points at a gateway on the VM host at 8100 and refuses to start without `GATEWAY_KEY`.

So on a VM I would use hosted Qdrant and Postgres and not the Compose ones, with an override file (not in the repo yet) like this:

```yaml
services:
  api:
    environment:
      DATABASE_URL: ${DATABASE_URL:?}
      QDRANT_URL: ${QDRANT_URL:?}
      GATEWAY_URL: ""
      TRUST_PROXY: "true"
    depends_on: !reset []
```

and start only the API: `docker compose -f docker-compose.yml -f docker-compose.vm.yml up -d --build api` with the secrets in `backend/.env` (Compose reads it as `env_file`). Put it behind a TLS proxy, and do not publish 8200 to the internet directly. I have not run this override. I checked only that the base Compose file parses. The worker runs inside the API process (`WORKER_ENABLED`, default true); there is no separate worker container.

### Smoke test

```
HOST=https://raghav-1729-diablo-ai-agent.hf.space
curl -s $HOST/health
curl -s $HOST/v1/status
curl -s -o /dev/null -w '%{http_code}\n' $HOST/ready
curl -s $HOST/v1/index/status
curl -s -o /dev/null -w '%{http_code}\n' $HOST/metrics                          # 404 without ADMIN_KEY set, 401 with it set
curl -s -H "X-Admin-Key: $ADMIN_KEY" $HOST/metrics | head
curl -N -s $HOST/v1/chat/stream -H 'content-type: application/json' \
  -d '{"message": "What is his LeetCode rating?", "history": []}'
```

Expect: `/health` returns `{"status":"ok","service":"api"}`; `/v1/status` has the sha you deployed as `version`; `/ready` is 200; `/v1/index/status` has a nonzero `chunks`.

A good chat stream sends `token` events and then one `done` event whose `kind` is `answer`, whose `response` equals the tokens joined, with `sources` before it listing my notes and `latency_ms` of `{retrieve, first_token, total}`. A good `done` looks like:

```
event: done
data: {"response": "...", "kind": "answer", "ui": null, "booking_confirmed": false, "booking_details": null, "truncated": false, "latency_ms": {"retrieve": ..., "first_token": ..., "total": ...}}
```

An `error` event instead means the model path is down: `model_unavailable` (check `HF_TOKEN` and the cap), `model_busy`, or `rate_limited` (the gateway). Then `/v1/status` `providers` shows why. The request id is in the `X-Request-Id` response header; `/v1/trace/<id>` shows what the answer used.

### Rollback

The deploy workflow does it by itself. Before pushing it reads the running `version` from `/v1/status`. If the new version never shows up in 60 tries ten seconds apart, or `/ready` fails, the Roll back step checks out the previous sha, writes it to `backend/VERSION` and force-pushes it to the Space. If no earlier version was known (the first deploy, or a previous sha not in this checkout) it stops with "no earlier version known". It does not undo data changes: the Qdrant and Postgres contents stay as they are. To roll back by hand, run the workflow from the old commit, or force-push that commit to the Space.

### Backups

- **Postgres** holds repos, index jobs, webhook deliveries, traces and chat events. Dump it from wherever it is hosted: `pg_dump "$DATABASE_URL" -Fc -f diablo-$(date +%F).dump`, and restore with `pg_restore -d "$DATABASE_URL" --clean diablo-<date>.dump`. Do the first restore on a throwaway database. No scheduled backup exists in the repo, and I have not tested a restore.
- **Qdrant** can be rebuilt from the repos and my notes (`backend/data/`) with `rebuild --now`, so I do not back it up. How long a rebuild takes is not measured. Unchanged files are skipped by blob sha, so a rebuild of an up-to-date index is mostly GitHub calls.

### Logs

The app logs one JSON object per line to stdout: `ts`, `level`, `logger`, `msg`, `request_id`, plus any extra fields. On a Space they are in the Logs tab. The request id is also returned as `X-Request-Id`, so a visitor's report can be matched to log lines. The client address is not logged; only a salted hash of it goes to the gateway. If a caller sends its own request id it is logged as `client_request_id`. Level is `LOG_LEVEL`, default INFO. Space logs are not kept for long and nothing ships them anywhere (not in the repo yet).

### What is not built yet or not tested live

- Deploy: the workflow has never run; no Space is serving this version.
- CI: never run, because nothing is pushed. That includes the Trivy step.
- Booking: tested against a fake Cal.com only; no live booking.
- Voice: `vapi_setup.py` has never been run, and no real Vapi call has been made.
- Webhooks: tested with GitHub faked; `register_webhooks.py` has never run against GitHub and no real webhook is registered.
- Monitoring: no Prometheus, Grafana or alert file in the repo, and no metric for requests, first token, retrieval or refusals.
- A hosted gateway: there is none, so a deployment today is direct-only with the process-wide cap.
