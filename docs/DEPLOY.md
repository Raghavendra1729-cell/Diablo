# Deploy and monitor

This is the one page for putting Diablo on a VM and watching it. It is deployed: I ran `scripts/vm-setup.sh` and then `scripts/deploy.sh` on the VM over ssh, and the site has real certificates. The GitHub deploy workflow has not run yet (`DEPLOY_ENABLED` is off), and no real Vapi call has been made. What I did run locally is listed under "What was run and what was not" at the end. The Prometheus scrape job, the alert rules and a Grafana dashboard are in `monitoring/`.

The settings table is in [RUNBOOK.md](RUNBOOK.md#settings-and-secrets). The endpoints are in [API.md](API.md).

## 1. Before you deploy

### The setup

One Oracle Cloud Ubuntu 24.04 ARM VM runs Docker Compose with two projects. The gateway repo (`/srv/gateway`) owns ports 80 and 443 through its Caddy container, and Caddy serves two host names: the gateway's and Diablo's. Diablo (`/srv/diablo`, `docker-compose.prod.yml`) runs the app, Postgres 16 and Qdrant in containers with volumes. The app image is built from the `Dockerfile` (the backend serves the built UI, so the browser calls its own origin) and listens on 8200 inside its container. No container of Diablo publishes a host port.

| Service | `edge` | `monitor` | project-internal network |
|---|---|---|---|
| Caddy (gateway repo) | yes | no | gateway's own |
| gateway, gateway Postgres, Redis | no | no | gateway's own |
| Prometheus (gateway repo, optional) | no | yes | gateway's own |
| Diablo app | yes | yes | `backend` |
| Diablo Postgres, Qdrant | no | no | `backend` (internal, no outside access) |

Diablo calls the gateway through a second Caddy listener, `http://caddy:8081/v1`, which has no host port. The gateway is not on `edge` because it trusts `X-Forwarded-For` and a container that could reach it directly could send a made-up one; Caddy writes the real address. The gateway's `docs/DEPLOY.md` has the other side of this.

### Host names

Two names that resolve to the VM's public IP before the first deploy, for example `diablo-x.duckdns.org` and `gw-x.duckdns.org`, or `<ip>.sslip.io` style names. They are plain values: `SITE_ADDRESS` in the gateway's `.env` and `DIABLO_ADDRESS` in Diablo's.

### Values in `/srv/diablo/.env`

Copy `.env.example`, fill it in, `chmod 600 .env`. `scripts/deploy.sh` stops if the mode is not 600 and never prints a value. `docker-compose.prod.yml` refuses to start without the first five.

| Item | What it is | How to get it |
|---|---|---|
| `ADMIN_KEY` | Opens `/admin` and `/metrics` (header `X-Admin-Key` or `Authorization: Bearer`). At least 32 characters, or both are off (404) | `openssl rand -hex 32` |
| `METRICS_TOKEN` | Bearer token that opens `/metrics` only; Prometheus gets this one, never the admin key. At least 32 characters, or it is ignored | `openssl rand -hex 32` |
| `POSTGRES_PASSWORD` | Letters and digits only, because it goes into the database URL. Postgres reads it only when its volume is first created | `openssl rand -hex 24` |
| `VISITOR_ID_SALT` | Salt for the hashed visitor id | `openssl rand -hex 32` |
| `GATEWAY_KEY` | The key the gateway gave Diablo | `seed_key` in the gateway container, see the README |
| `DIABLO_ADDRESS` | Host name Caddy serves Diablo on; `deploy.sh` checks it is set | see above |
| `HF_TOKEN` | Optional. The direct model path when the gateway is down | huggingface.co settings |
| `GITHUB_TOKEN` | Optional but needed for the first index. 5000 GitHub requests an hour instead of 60. Fine-grained, public repo read only | GitHub settings |
| `GITHUB_WEBHOOK_SECRET` | Optional. Webhook signature. Empty turns webhooks off | `openssl rand -hex 32`; the same value goes in the GitHub webhook |
| `CAL_API_KEY`, `CAL_EVENT_TYPE_ID` | Optional. Booking is on only when the key is set and the id is a number | Cal.com |
| `VAPI_SECRET` | Optional. Voice auth. Without it voice answers 401 | `openssl rand -hex 32` |
| `VOICE_NUMBER` | Optional. The phone number shown in the chat and on the status page | The Vapi number, written like `+19842419935` |
| `GATEWAY_URL`, `LOG_LEVEL` | Optional. Empty means `http://caddy:8081/v1` and INFO | |
| `EDGE_NETWORK`, `MONITOR_NETWORK`, `GATEWAY_DIR`, `CADDY_SITES_DIR`, `CADDY_HTTPS_PORT`, `GATEWAY_PROJECT` | Only to move things (defaults: `edge`, `monitor`, `/srv/gateway`, `$GATEWAY_DIR/caddy-sites`, 443, `gateway`). I changed them only for the local test | |

The compose file also forces `TRUST_PROXY=true`, `ALLOWED_ORIGINS` empty and `WORKER_ENABLED=true` whatever `.env` says: Caddy is always in front, the UI is the same origin, and the index worker runs inside the app process (webhooks only queue jobs for it). Never commit `.env`. Do not paste a key into an issue or a log.

### The first index fill

`/ready` answers 503 while the Qdrant collection is empty, so the very first deploy is run with `--allow-empty-index`, which turns that one reason into a warning, and the index is filled right after with `scripts/first-index.sh`. Every later deploy needs `/ready` to be 200, so a deploy that is run before the first fill is finished fails and rolls back.

`first-index.sh` runs `python -m src.indexing.cli rebuild --now` inside the app container: every repo in `repos.yaml` at its head, rows recorded in Postgres. It needs `GITHUB_TOKEN` in `.env` (it stops without one unless given `--without-token`) and makes one more GitHub call per repo than `index-corpus`. How long it takes is not measured, so start it where a dropped ssh session does not kill it: `nohup scripts/first-index.sh > first-index.log 2>&1 &`. It can be run again; files whose blob sha is already stored are skipped. The five repos that are in `repos.yaml` and not in `eval/corpus.yaml` (kyrosaga, Typeahead-System, Khaao, razor_pay-hackathon, CSES-BOOKMARKER) are only indexed by `rebuild` or `index-repo`.

### Models

The gateway is the normal path (`GATEWAY_URL`, `GATEWAY_KEY`). If it is down and `HF_TOKEN` is set, Diablo calls the Hugging Face router directly, under a cap of `FALLBACK_MAX_PER_MINUTE` (default 20) counted per process over a rolling minute. That cap does not know who is asking; the per-visitor and budget limits and the `rate_limited` errors the visitor sees all come from the gateway.

## 2. Image and dependency scan with Trivy

### What CI does

Two jobs in `.github/workflows/ci.yml` use `aquasecurity/trivy-action`, pinned by commit (v0.36.0), with `severity: CRITICAL,HIGH`, `ignore-unfixed: true`, `trivyignores: .trivyignore` and `exit-code: "1"`:

- `docker` builds the image as `diablo:ci` and scans it.
- `trivy-repo` scans the checkout (`scan-type: fs`, `scanners: vuln,secret,misconfig`): `backend/requirements.txt`, `chat-ui/package-lock.json`, any secret committed in a file, and the Dockerfile.

So a fixable HIGH or CRITICAL finding fails CI, and the deploy workflow only starts after CI passes. The misconfiguration scanner only reads the Dockerfile here. It does not read the Compose files, the Caddy template or the workflow files, so nothing scans those.

New CVEs appear without any commit, so `.github/workflows/security-scan.yml` runs both scans again every Monday (and on demand from the Actions tab) on `main`. A failed scheduled run emails whoever last changed the cron line.

### Run it locally

Trivy is installed on this machine. It is not light, so run it when nothing else heavy is running. Run the repo scan in a fresh clone, because it also reads an `.env` or `node_modules` in the folder you run it from.

```
docker build -t diablo:local --build-arg GIT_SHA=$(git rev-parse --short HEAD) .
trivy image --severity HIGH,CRITICAL --ignore-unfixed diablo:local
docker run --rm -v "$PWD":/repo aquasec/trivy:latest fs --scanners vuln,secret,misconfig \
  --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 /repo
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
| `diablo_chat_requests_total` | counter | `outcome` (`ok`, or the error code: `model_unavailable`, `model_busy`, `rate_limited`, `internal`, `cancelled`), `kind` (`answer`, `private`, `not_covered`, `off_topic`; `none` when the request failed) | Chat requests, web and voice, by how they ended and what the reply was |
| `diablo_first_token_seconds` | histogram | none, buckets 0.25 to 30 s | Seconds from the request to the first streamed token |
| `diablo_answer_seconds` | histogram | none, buckets 0.5 to 60 s | Seconds from the request to the finished answer |
| `diablo_retrieval_seconds` | histogram | none, buckets 0.05 to 5 s | Seconds spent retrieving context (not recorded for a blocked question) |
| `diablo_tool_calls_total` | counter | `tool` (`check_availability`, `book_meeting`, `read_file`), `result` (`ok`, `error`) | Tool calls the model asked for |
| `diablo_llm_fallback_refused_total` | counter | none | Direct calls refused by the `FALLBACK_MAX_PER_MINUTE` cap |
| `diablo_build_info` | gauge | `version` | Always 1; the label is the deployed version (the sha from `backend/VERSION`) |

The three timing histograms are filled from the timings the chat service already measures (the same ones in the `done` event and the trace), when the reply is recorded. No label holds a visitor id, an address or any message text.

Python process metrics from `prometheus_client` (`process_*`, `python_*`) are in the output too.

Still not measured (not in the repo yet): a per-channel split of requests (web or voice), the model token counts, and the cost of a call. A request cancelled by the visitor is counted as `cancelled` but has no timing.

### Protection

`/metrics` and every `/admin` route need `ADMIN_KEY` of at least 32 characters, sent as the header `X-Admin-Key`, or as `Authorization: Bearer <ADMIN_KEY>`. `/metrics` also takes `Authorization: Bearer <METRICS_TOKEN>` when `METRICS_TOKEN` (also at least 32 characters) is set. That token is accepted by `/metrics` and by nothing else: on `/admin` it is a 401, so Prometheus never holds a credential that can change anything. Prometheus can send only `Authorization`, from a file. All comparisons are constant time. If neither `ADMIN_KEY` nor `METRICS_TOKEN` is long enough, `/metrics` answers 404, and `/admin` answers 404 without `ADMIN_KEY`. With a key set, a missing or wrong key gets 401. When `METRICS_TOKEN` is empty, `/metrics` takes only the admin key, as it did before the token existed. The prod Compose file requires `METRICS_TOKEN`.

Caddy answers 404 for `/metrics` on Diablo's public host name whatever the token, so only Prometheus, over the `monitor` network, reaches it.

### Other health and status endpoints

| Endpoint | Auth | For |
|---|---|---|
| `GET /health` | none | The process is up. The Dockerfile and Compose healthchecks use it. It checks nothing else |
| `GET /ready` | none | 200 only when Qdrant has the collection with at least one chunk and Postgres answers. 503 otherwise, with `checks` and `features` in the body. `scripts/deploy.sh` and the deploy workflow use it |
| `GET /v1/status` | none | `version` (the deployed sha), index freshness, latest eval numbers, first-token and total latency p50 and p95, gateway state, `fallbacks_24h`, `errors_24h`, features. `scripts/deploy.sh` compares it with the commit it deployed |
| `GET /v1/index/status` | none | Per-repo indexed sha and time, job counts (`queued`, `running`, `failed`), chunk count |
| `GET /admin/jobs?status=failed` | `X-Admin-Key` | The last 100 index jobs with the error text. Retry with `POST /admin/jobs/{id}/retry` |

## 4. Prometheus, alerts and the dashboard

Files in `monitoring/`:

| File | What it is |
|---|---|
| `prometheus.yml` | The `diablo` scrape job with the bearer token read from a file; target `diablo:8200` over the `monitor` network |
| `alerts.yml` | Alert rules, only on metric names listed above. Checked with `promtool check rules` and `check config` from the `prom/prometheus` image |
| `grafana/dashboards/diablo.json` | The "Diablo" dashboard, 15 s refresh, data source uid `prometheus` |
| `metrics_token` | Not in git (listed in `.gitignore`). Only the `METRICS_TOKEN` value, mode 600 |

The token goes in the file, never in the YAML.

### On the VM: the gateway's monitoring stack

The gateway project has `docker-compose.monitoring.yml` with Prometheus on 127.0.0.1:9090 and Grafana on 127.0.0.1:3001. On the VM, its `scripts/deploy.sh` also adds `docker-compose.monitoring.prod.yml` when `GRAFANA_ADMIN_PASSWORD` is set. That puts Prometheus on the `monitor` network, which only Prometheus and Diablo's app are on, and its `diablo` job scrapes `diablo:8200` with the bearer token read from `/srv/gateway/monitoring/diablo_token`. Diablo's `scripts/deploy.sh` writes that file from `METRICS_TOKEN` (never `ADMIN_KEY`), removing and recreating it with mode 600 each time. Dashboard and alerts:

1. Dashboard: copy `diablo/monitoring/grafana/dashboards/diablo.json` to `gateway/monitoring/grafana/dashboards/diablo.json`. Grafana reads that folder, and the data source already has uid `prometheus`.
2. Alerts: copy `diablo/monitoring/alerts.yml` to `gateway/monitoring/diablo_alerts.yml`, mount it in the `prometheus` service as `/etc/prometheus/diablo_alerts.yml`, and add that path under `rule_files` in `gateway/monitoring/prometheus.yml` next to the gateway's own `alerts.yml`.
3. Restart Prometheus and Grafana with the gateway's `scripts/deploy.sh`, or `docker compose -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.monitoring.yml -f docker-compose.monitoring.prod.yml up -d prometheus grafana` in `/srv/gateway`.

Diablo's app can reach Prometheus's web API on the `monitor` network. It holds metrics only, the API is read-only (no Compose file starts it with `--web.enable-lifecycle` or `--web.enable-admin-api`), and I accepted it because the alternative was a proxy or a host port in front of Prometheus. The gateway's `docs/DEPLOY.md` says what the labels hold.

### Any other Prometheus

`monitoring/prometheus.yml` here is for a Prometheus that can reach the app as `diablo:8200`, with the token at `/etc/prometheus/metrics_token`. Example, with the file made from `METRICS_TOKEN`:

```
docker run -d --name diablo-prometheus -p 127.0.0.1:9091:9090 --network monitor \
  -v $PWD/monitoring/prometheus.yml:/etc/prometheus/prometheus.yml:ro \
  -v $PWD/monitoring/alerts.yml:/etc/prometheus/alerts.yml:ro \
  -v $PWD/monitoring/metrics_token:/etc/prometheus/metrics_token:ro \
  prom/prometheus
```

In Grafana add a Prometheus data source with uid `prometheus`, then Dashboards, Import, upload `diablo.json`. Neither Prometheus nor Grafana may face the internet without auth; bind them to 127.0.0.1 and use an SSH tunnel. Pin image versions once you pick them.

### Alert rules

`monitoring/alerts.yml` has: `DiabloDown`, `ModelCallsFailing`, `ChatErrorRateHigh`, `SlowFirstToken` (p95 above 8 s), `GatewayFallingBack`, `DirectCapRefusing`, `IndexJobsFailing`, `PushSlowToSearchable` and `WebhooksRejected`. The thresholds are starting points I would tune after seeing real traffic.

### Dashboard panels

Chat requests per second by outcome, replies by kind, first token p50 and p95, answer time p50 and p95, retrieval p95, model calls by provider and outcome, fallbacks and cap refusals, tool calls, index jobs by status, push to searchable p95, webhooks by result, and the build version.

## 5. Deploy steps

### One-time, on the VM

1. Create the VM (Ubuntu 24.04 ARM), allow ingress on 80 and 443 in the subnet's security list and 22 from my IP only, and point the two host names at it.
2. Set up the gateway first, as its `docs/DEPLOY.md` says: its `scripts/vm-setup.sh` installs Docker, opens the ports and creates the `edge` and `monitor` networks; fill `/srv/gateway/.env` and deploy it, so Caddy is running.
3. Diablo: `REPO_URL=https://github.com/<owner>/<repo>.git bash scripts/vm-setup.sh` (copy the file over, since the repo is not on the VM yet). It only clones into `/srv/diablo` and creates the two networks if they are missing. Then create `/srv/diablo/.env` as in section 1.
4. First deploy by hand: `cd /srv/diablo && scripts/deploy.sh <sha> --allow-empty-index`, then `scripts/first-index.sh`.
5. After the index is filled, run the same deploy again without the flag, or just push to `main`.

### One-time, GitHub

Create an environment called `production` in the Diablo repo with:

| Kind | Name | Value |
|---|---|---|
| secret | `DEPLOY_HOST` | the VM's address |
| secret | `DEPLOY_USER` | the ssh user |
| secret | `DEPLOY_SSH_KEY` | private key whose public half is in the VM user's `authorized_keys` |
| secret | `DEPLOY_KNOWN_HOSTS` | the VM's host key line from `ssh-keyscan -t ed25519 <host>`; compare the fingerprint with the Oracle console before saving |
| repository variable (not in the environment) | `DEPLOY_ENABLED` | `true` once the VM and the four secrets are in place; until then the deploy workflow skips instead of failing |
| variable | `PUBLIC_URL` | `https://<DIABLO_ADDRESS>`, no trailing slash |

The workflow connects with `StrictHostKeyChecking=yes` against that pinned host key. Add yourself as a required reviewer on the environment if you want to approve each deploy.

### Every deploy

`.github/workflows/deploy.yml` runs after CI passes on a push to this repo's `main` (never for pull requests), or by hand from `main`. It writes the key to a temporary file with mode 600, runs `cd /srv/diablo && scripts/deploy.sh <sha>` over ssh, deletes the file, then checks the public URL: `/health` and `/ready` must be 200 and `/metrics` 404. Two deploys never run at once. Nothing in this repo pushes to a Hugging Face Space any more.

What `scripts/deploy.sh <sha> [--allow-empty-index] [--check-proxy]` does, in order:

1. Refuses to start if `.env` is missing or not mode 600, the argument is not a hex sha, tracked files have local changes, a required value is empty, `ADMIN_KEY` or `METRICS_TOKEN` is under 32 characters, or `POSTGRES_PASSWORD` is not letters and digits. It never prints a value from `.env`.
2. Records the image tag that is running and healthy. On a first deploy there is none and no rollback.
3. `git fetch`, checks the commit out (detached), builds `diablo-app:<short sha>` (the sha is also baked in as `GIT_SHA`) and runs `docker compose -f docker-compose.prod.yml up -d`. Postgres and Qdrant keep running.
4. Waits up to 180 s (`WAIT_SECONDS`) for the app container to be healthy.
5. Smoke test from inside the container: `/health` and `/v1/status` must answer 200, `/v1/status` must report the sha just deployed, and `/ready` must be 200 (or, with `--allow-empty-index`, 503 only because Postgres answers and the collection has no chunks, which prints a warning).
6. If step 3 to 5 fails, it checks out the previous commit, starts the previous tag with `--no-build`, waits and runs the smoke test again, then exits non-zero either way.
7. After a good deploy it writes `METRICS_TOKEN` to the gateway's `monitoring/diablo_token` (if that folder exists), then runs `scripts/caddy-site.sh`, which fills `caddy-sites/diablo.caddy.template` with `DIABLO_ADDRESS`, writes it as `diablo.caddy` in the gateway's `caddy-sites` folder, runs `caddy validate` and `caddy reload` in the Caddy container, and puts the old file back if either fails. A Caddy failure does not roll the app back, because it is not about the version; it says what to fix and to run `scripts/caddy-site.sh` again.
8. With `--check-proxy` it asks Caddy on the VM for `/health` (200) and `/metrics` (404). That needs a real host name.

To check the Compose file without starting anything: `docker compose -f docker-compose.prod.yml config -q` (it fails when a required value is missing).

### Smoke test

```
HOST=https://<DIABLO_ADDRESS>
curl -s $HOST/health
curl -s $HOST/v1/status
curl -s -o /dev/null -w '%{http_code}\n' $HOST/ready
curl -s $HOST/v1/index/status
curl -s -o /dev/null -w '%{http_code}\n' $HOST/metrics                          # 404 through Caddy
curl -N -s $HOST/v1/chat/stream -H 'content-type: application/json' \
  -d '{"message": "What is his LeetCode rating?", "history": []}'
```

Expect: `/health` returns `{"status":"ok","service":"api"}`; `/v1/status` has the sha you deployed as `version`; `/ready` is 200; `/v1/index/status` has a nonzero `chunks`.

A good chat stream sends `token` events and then one `done` event whose `kind` is `answer`, whose `response` equals the tokens joined, with `sources` before it listing my notes and `latency_ms` of `{retrieve, first_token, total}`. A good `done` looks like:

```
event: done
data: {"response": "...", "kind": "answer", "ui": null, "booking_confirmed": false, "booking_details": null, "truncated": false, "latency_ms": {"retrieve": ..., "first_token": ..., "total": ...}}
```

An `error` event instead means the model path is down: `model_unavailable` (check the gateway and `HF_TOKEN`), `model_busy`, or `rate_limited` (the gateway). Then `/v1/status` `providers` shows why. The request id is in the `X-Request-Id` response header; `/v1/trace/<id>` shows what the answer used.

### Rollback

Every deploy builds `diablo-app:<short sha>` and the old tags stay on the host, so a rollback rebuilds nothing. `scripts/deploy.sh` does it by itself when the new version is not healthy or fails the smoke test (step 6 above). By hand, if a deploy passed but the version turned out bad:

```
cd /srv/diablo
git checkout --detach <previous sha>
DIABLO_TAG=<previous sha> docker compose -f docker-compose.prod.yml up -d --no-build
```

It does not undo data changes: the Qdrant and Postgres volumes stay as they are. Old image tags are removed by nothing; `docker rmi diablo-app:<sha>` when the disk fills, keeping the last few.

### Backups

- **Postgres** holds repos, index jobs, webhook deliveries, traces and chat events, in the `diablo_prod_pg` volume. Dump it with `docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U diablo -d diablo -Fc > diablo-$(date +%F).dump`, copy the file off the VM, and restore into an empty database with `exec -T postgres pg_restore -U diablo -d diablo --clean --if-exists < diablo-<date>.dump`. Do the first restore on a throwaway database. No scheduled backup exists in the repo, and I have not tested a restore.
- **Qdrant** (volume `diablo_prod_qdrant`) can be rebuilt from the repos and my notes (`backend/data/`) with `scripts/first-index.sh`, so I do not back it up. How long a rebuild takes is not measured. Unchanged files are skipped by blob sha, so a rebuild of an up-to-date index is mostly GitHub calls.

### Logs

The app logs one JSON object per line to stdout: `ts`, `level`, `logger`, `msg`, `request_id`, plus any extra fields. `docker compose -f docker-compose.prod.yml logs diablo` reads them. The request id is also returned as `X-Request-Id`, so a visitor's report can be matched to log lines. The client address is not logged; only a salted hash of it goes to the gateway. If a caller sends its own request id it is logged as `client_request_id`. Level is `LOG_LEVEL`, default INFO. The prod file sets the `json-file` driver with `max-size: 10m` and `max-file: 5` on every service, so a container keeps about 50 MB of logs and older lines are gone. Nothing ships them anywhere.

### What was run and what was not

Run on my laptop (arm64, the same architecture as the VM), with the gateway's test stack and this one side by side, Caddy on `localhost` ports 18080 and 18443, and the Docker networks renamed with `EDGE_NETWORK` and `MONITOR_NETWORK`:

- `docker compose config -q` for the prod file, including with each required value missing (it refuses).
- A first `scripts/deploy.sh --allow-empty-index --check-proxy` (the `/ready` warning showed), a second deploy with a filled index, and a deliberately broken commit that rolled back to the second one.
- `scripts/caddy-site.sh`: Caddy served the gateway's name and `diablo.localhost` from one container, a second run changed nothing, and `/metrics` answered 404 on both.
- Diablo reaching the gateway through `caddy:8081`, and not reaching `gateway:8100` by name.
- The gateway's Prometheus on the `monitor` network scraping `diablo:8200` with `METRICS_TOKEN`; that token got 401 on `/admin/jobs`.
- The notes in `backend/data/` indexed from disk inside the container, offline, which also showed fastembed and onnxruntime working in the image.

In the local deploys the image was `diablo:local` plus the current `backend/`, so the `Dockerfile` itself was only checked by reading on the laptop; the VM built it for real (below).

On the VM (Ubuntu 24.04, Oracle Cloud Always Free ARM):

- `scripts/vm-setup.sh`, then `scripts/deploy.sh` over ssh. The VM built the image `diablo-app:38f1f92` from the whole `Dockerfile`.
- Diablo is served at https://diablo-raghav.duckdns.org next to the gateway, with real Let's Encrypt certificates from the gateway's Caddy.
- `scripts/first-index.sh` against real GitHub: 27 repos indexed, no failed jobs.
- A real chat through the site answered with sources, going Diablo to the gateway to Hugging Face.
- The gateway's Prometheus on the VM scrapes the deployed Diablo with `METRICS_TOKEN`, and the target is up.

Not run: the GitHub deploy workflow and its ssh step.

### What is not built yet or not tested live

- Deploy: the workflow has not run, because `DEPLOY_ENABLED` is off; every Deploy run is skipped. The VM was deployed with `scripts/deploy.sh` over ssh.
- CI: the repo is pushed and CI, including the Trivy step, passes on the latest commit.
- Booking: `/ready` shows booking true and `/v1/availability` returned real slots from Cal.com; no booking has been made live.
- Voice: I ran `vapi_setup.py` against the live site and attached the assistant to the Vapi number. I sent the endpoint the same kind of request Vapi sends: 401 without the secret, 401 with a wrong one, and a streamed answer with the right one. No real phone call or Vapi web call has been made yet.
- Webhooks: tested with GitHub faked; `register_webhooks.py` has never run against GitHub and no real webhook is registered.
- Monitoring: the gateway's Prometheus scrapes the deployed Diablo. Diablo's alert rules and dashboard are not loaded on the VM yet, and there is no Alertmanager, so no alert has been delivered anywhere.

## 6. Deployment strategy

How a commit gets onto the VM and what protects it on the way. This describes `scripts/deploy.sh` and `.github/workflows/deploy.yml` as they are written.

1. **What can start a deploy.** `deploy.yml` runs when `CI` finishes successfully for a push to `main` in this repo, or by hand from `main`. A pull request or another branch never deploys. CI includes the tests, the eval gate, the image scan and the repo scan, so a commit that fails one of them is not deployed. The whole job is skipped until the repository variable `DEPLOY_ENABLED` is `true`.
2. **Secrets.** The job runs in the `production` environment, and the ssh key, host, user and pinned host key are secrets of that environment; the workflow token is read-only and the ssh connection uses `StrictHostKeyChecking=yes`. On the VM the application secrets live only in `/srv/diablo/.env`; `deploy.sh` refuses to run unless that file has mode 600, and it never prints a value from it. Rules on the environment itself (only `main`, a required reviewer) are settings in GitHub, not something the repo can enforce.
3. **One deploy at a time.** The `deploy` concurrency group has `cancel-in-progress: false`, so a second deploy waits for the first instead of cutting it off. The group is per repository, so a Diablo deploy and a gateway deploy can overlap on the VM.
4. **Build from the exact commit, on the VM.** The workflow passes the full commit sha of the CI run, not "latest main". `deploy.sh` fetches, checks that commit out and builds the image as `diablo-app:<short sha>`, with the sha also baked in as `GIT_SHA`.
5. **Replace the container.** `docker compose -f docker-compose.prod.yml up -d` recreates the app container with the new tag. Postgres and Qdrant keep running. The build is finished before this step, so the gap is the container swap plus its start-up.
6. **Health gate.** The script waits up to 180 seconds (`WAIT_SECONDS`) for the container's health check to pass, and stops waiting early if the container exits or keeps restarting.
7. **Smoke test on the VM.** From inside the container: `/health` and `/v1/status` must answer 200 (each retried five times), `/ready` must be 200 (the only exception is `--allow-empty-index` on the first deploy, which accepts a 503 caused by an empty Qdrant collection), and `/v1/status` must report the sha that was just deployed, so an old container that is still answering cannot pass.
8. **Automatic rollback.** If the build, the start, the health gate or the smoke test fails, the script checks out the commit of the tag that was running before, starts that tag with `--no-build`, waits for health, runs the smoke test again and exits non-zero either way, so the workflow run is red. On a first deploy nothing was running, so there is nothing to roll back to.
9. **After the app is up.** The script writes the metrics token for Prometheus and installs Diablo's site in the gateway's Caddy (`scripts/caddy-site.sh`). A failure there does not roll back, because it is not about the version; the script says what to fix.
10. **Public check.** When the script succeeds, the workflow calls the public URL: `/health` with retries, `/ready`, and `/metrics` must answer 404. This check goes through Caddy and TLS, which the checks in step 7 do not. If it fails the run is red, but it does not roll back; only the script rolls back.
11. **Scans.** The image and the repo files are scanned on every push in CI and again every week (section 2).

### What this is not

- It is not zero downtime and not blue/green. There is one VM and one app container. While the old container is stopped and the new one is not healthy yet, requests through Caddy fail. I have not measured how long that is; it is the start-up time of the app.
- There is no registry. Images are built on the VM, so a rollback only works while the previous `diablo-app:<sha>` is still on the disk. Nothing removes old tags, but if I delete one or lose the VM, the way back is to check out the old commit and rebuild by hand. The build also uses the VM's CPU and memory while Diablo is serving.
- There is no canary. Every request goes to the new version as soon as it is up.
- Rollback is for code. The Postgres and Qdrant volumes are not rolled back (section 5, Rollback).

### What I would change with more than one machine

- Build the image once in CI and push it to a registry, then deploy it by digest. Every machine runs the same bytes, and a rollback means deploying the previous digest, not hoping an old tag is still on a disk.
- Put the machines behind a load balancer and bring the new version up next to the old one: blue/green (switch all traffic after the new set passes its checks, keep the old set for a quick switch back) or canary (send a small share, compare error rate and latency from `/metrics`, then widen).
- Write database migrations so the old code still works on the new schema (add first, remove later), because during a rollout both versions run against the same database and a code rollback cannot undo a migration.
