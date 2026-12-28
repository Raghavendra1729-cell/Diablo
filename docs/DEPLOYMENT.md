# Deployment

How a commit of this repo gets onto the server, how it comes back off, and how to set it up again from zero. Why I chose this way is in [DECISIONS.md](DECISIONS.md#deployment).

The gateway repo has the other half: it owns Caddy, the monitoring, the server setup and `ops/vm-deploy`, the command that both apps' deploy keys run ([its DEPLOYMENT.md](https://github.com/Raghavendra1729-cell/llm-gateway/blob/main/docs/DEPLOYMENT.md)).

Links: [live site](https://diablo-raghav.duckdns.org), [running version](https://diablo-raghav.duckdns.org/v1/status), [CI and deploy runs](https://github.com/Raghavendra1729-cell/Diablo/actions), [container image](https://github.com/Raghavendra1729-cell/Diablo/pkgs/container/diablo).

## The server

Diablo runs on the same machine as the gateway: one free Oracle Cloud VM with 2 ARM cores (Ampere A1), 12 GB of memory and a 50 GB disk, Ubuntu 24.04. That is all of Oracle's free ARM allowance. The gateway's page has the details and the open ports.

| Thing | Value |
|---|---|
| Host name and TLS | https://diablo-raghav.duckdns.org (DuckDNS). The gateway's Caddy serves it with a Let's Encrypt certificate |
| Folders | `/srv/diablo` (this repo), `/srv/deploy` (state, lock, deploy log), `/srv/backups` (database dumps) |
| Compose project | `diablo`, from `docker-compose.prod.yml`: the app (limit 5 GB), Postgres 16 (512 MB) and Qdrant 1.12.6 (1 GB). No container publishes a host port |
| Networks | `edge` (Caddy and the app), `monitor` (Prometheus and the app), `backend` (this project only, internal) |
| Image | `ghcr.io/raghavendra1729-cell/diablo`, tags `sha-<commit>` and `main`, public |

The picture is in [ARCHITECTURE.md](ARCHITECTURE.md#where-it-runs). Backups, logs, monitoring and the memory limits are in [OPERATIONS.md](OPERATIONS.md).

## From push to live

```mermaid
flowchart TD
  A["git push to main"] --> B["CI: tests, search<br/>eval, UI, config<br/>checks, repo scan"]
  B -->|"anything fails"| X1["Nothing is pushed<br/>or deployed"]
  B --> C["Image job, arm64:<br/>build once, scan<br/>that image"]
  C -->|"build error or finding"| X1
  C --> D["Push to ghcr.io,<br/>hand on the digest"]
  D --> F["deploy.yml: ssh<br/>with the deploy key"]
  F --> G["On the server:<br/>vm-deploy, then<br/>scripts/deploy.sh"]
  G -->|"pull or dump fails,<br/>wrong or older commit"| X3["Refused, running<br/>version untouched"]
  G --> H["Replace the app,<br/>wait for health,<br/>check the version"]
  H -->|"fails"| R1["deploy.sh puts the<br/>old version back,<br/>the run is red"]
  H --> I["The workflow asks<br/>the public URL for<br/>up to 2 minutes"]
  I -->|"fails"| R2["The workflow rolls<br/>back over ssh,<br/>the run is red"]
  I --> J["Live"]
```

1. **Checks**, in parallel (`.github/workflows/ci.yml`, also on pull requests).
   - `backend`: ruff and the unit tests. `integration`: tests with a real Postgres and Qdrant.
   - `eval-gate`: indexes the pinned corpus and fails when the search drops under its minimums ([TESTING.md](TESTING.md#the-gate)). It also runs the answer path once with the mock model.
   - `frontend`: lint, type check, tests and build of the chat UI.
   - `checks`: shellcheck, the tests of the deploy scripts, `docker compose config`, `promtool` on the alert rules, `caddy validate` on the site block, actionlint.
   - `trivy-repo`: dependencies, secrets and the Dockerfile.
2. **One image.** The `image` job needs all of them. It builds on a native arm64 runner, because the server is arm64, with the commit baked in, and scans that exact image for fixable high and critical findings. On a push to `main` it pushes the image and passes on its digest.
3. **Deploy job.** Only for a push to `main`, and only when the repository variable `DEPLOY_ENABLED` is `true`. It runs in the `production` environment, one deploy at a time, and connects with a pinned host key.
4. **`vm-deploy diablo`** is all the deploy key can run. It accepts `deploy <sha> <image>`, `rollback` and `status`, insists on this repo's image, requires the commit to be on `origin/main` and a clean working tree, checks the commit out and starts `scripts/deploy.sh`.
5. **`deploy.sh`**, in order:
   1. Takes the host-wide lock, so a gateway deploy and a Diablo deploy never overlap. A dropped ssh connection cannot stop it halfway.
   2. Refuses a commit older than the running one, unless `--allow-older`.
   3. Pulls the image before it touches anything. It refuses when the pull fails or when the image was not built from this commit.
   4. Takes a database dump first when `backend/src/db/migrations` changed, and refuses if that fails.
   5. Replaces the app container. Postgres and Qdrant keep running.
   6. Waits up to 180 s for the health check. Then it asks `/health`, `/ready` and `/v1/status` from inside the container and compares the version with the commit.
   7. If any of that fails, it puts back what was running before.
   8. If all is well, it writes `/srv/deploy/diablo.state` and a line in `deploys.log`, keeps the newest three images plus the ones a rollback needs, writes the token file for Prometheus, and puts Diablo's site block into Caddy (`scripts/caddy-site.sh`).
6. **Public check.** The workflow asks the public URL for `/health` (200), `/ready` (200), `/metrics` (404) and `/v1/status` (this commit) for up to 2 minutes. This goes through Caddy and TLS. If it fails, the workflow runs `rollback` over ssh and checks again.

| Exit code of `deploy.sh` | Meaning |
|---|---|
| 0 | deployed |
| 1 | failed, and the old version is back |
| 2 | failed, and the rollback failed too: see [below](#when-a-rollback-fails) |
| 3 | refused, nothing was touched |
| 4 | the new version runs and is healthy, but its Caddy site or the `--check-proxy` test failed. No rollback. Fix what the output says and run `scripts/caddy-site.sh` |

### What a visitor notices

While a deploy replaces the container, nothing answers on its port for about 2 seconds, and then the new version needs a few more seconds to load. Caddy keeps the requests that come in that time and tries again until the new version answers, for up to 15 seconds. So a visitor waits and does not see an error.

I measured it on 29 December 2026 on my laptop, in a copy of the server: the same images, Caddy files and deploy script, and about 10 requests a second (the page, `/health`, a small POST) for 20 to 50 seconds around each deploy.

| Three deploys each | Failed before | Failed now | Longest wait now |
|---|---|---|---|
| Nobody is getting an answer | 51 of 808 | 0 of 770 | 9.7 s |
| An answer is running | 290 of 1,275 | 0 of 731 | 7.6 s |

On the live site a probe that asked once a second during two deploys had counted 1 failed check of 269 and 1 of 281 before the change.

- **An answer that is running** is finished by the old version, for up to 30 seconds. New requests wait in Caddy until then, so a visitor can still get a 502 when an answer runs for more than 15 seconds after the deploy started.
- **A question is sent once.** Caddy tries again only while it cannot connect. Once the app has the question, it is not sent again.
- **When the app is really down,** a visitor waits 15 seconds and then gets a 502.

## Credentials

- **GitHub, `production` environment** (only for `main`): secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` and `DEPLOY_KNOWN_HOSTS` (the line from `ssh-keyscan -t ed25519 <host>`; compare its fingerprint with the Oracle console before saving), and the variable `PUBLIC_URL` (`https://diablo-raghav.duckdns.org`, no trailing slash). `DEPLOY_ENABLED` is a repository variable.
- **On the server, `~/.ssh/authorized_keys`:** `restrict,command="/usr/local/bin/vm-deploy diablo" ssh-ed25519 ... gh-deploy-diablo`. `restrict` turns off port forwarding, a terminal and agent forwarding. The app name comes from this line, so the Diablo key cannot deploy the gateway.
- **`/srv/diablo/.env`, mode 600,** has every application secret. `deploy.sh` stops if the mode is not 600 and never prints a value. No secret is in git or in the image: `.env.example` has empty values, and Trivy scans the repo for secrets in every CI run.

## Settings

Everything the server needs is in `/srv/diablo/.env`. Uncomment `COMPOSE_FILE=docker-compose.prod.yml` in it, so a plain `docker compose` in that folder can never start the dev stack by mistake. `docker-compose.prod.yml` refuses to start without the first five values below.

| Item | What it is | How to get it |
|---|---|---|
| `ADMIN_KEY` | Opens `/admin` and `/metrics` (header `X-Admin-Key` or `Authorization: Bearer`). At least 32 characters, or both are off (404) | `openssl rand -hex 32` |
| `METRICS_TOKEN` | Bearer token that opens `/metrics` only. Prometheus gets this one, never the admin key. At least 32 characters, or it is ignored | `openssl rand -hex 32` |
| `POSTGRES_PASSWORD` | Letters and digits only, because it goes into the database URL. Postgres reads it only when its volume is first created | `openssl rand -hex 24` |
| `VISITOR_ID_SALT` | Salt for the hashed visitor id | `openssl rand -hex 32` |
| `GATEWAY_KEY` | The key the gateway gave Diablo | `seed_key` in the gateway container, see [OPERATIONS.md](OPERATIONS.md#running-it-on-a-laptop) |
| `DIABLO_ADDRESS` | Host name Caddy serves Diablo on; `deploy.sh` checks it is set | `diablo-raghav.duckdns.org` |
| `HF_TOKEN` | Optional. Lets Diablo call the Hugging Face router directly when the gateway is down. Empty on the VM, so there is no direct fallback | huggingface.co settings |
| `GITHUB_TOKEN` | Needed for the first index. 5000 GitHub requests an hour instead of 60. Fine-grained, public repo read only | GitHub settings |
| `GITHUB_WEBHOOK_SECRET` | Optional. Webhook signature. Empty turns webhooks off | `openssl rand -hex 32`; the same value goes in the GitHub webhook |
| `CAL_API_KEY`, `CAL_EVENT_TYPE_ID` | Optional. Booking is on only when the key is set and the id is a number | Cal.com |
| `VAPI_SECRET` | Optional. Voice auth. Without it voice answers 401 | `openssl rand -hex 32` |
| `VOICE_NUMBER` | Optional. The phone number shown in the chat | The Vapi number. |
| `LIVE_METRICS_URL` | Optional. The metrics page links to this address | The public Grafana view |
| `GATEWAY_URL`, `LOG_LEVEL` | Optional. Empty means `http://caddy:8081/v1` and INFO | |
| `EDGE_NETWORK`, `MONITOR_NETWORK`, `GATEWAY_DIR`, `CADDY_SITES_DIR`, `CADDY_HTTPS_PORT`, `GATEWAY_PROJECT` | Only to move things (defaults: `edge`, `monitor`, `/srv/gateway`, `$GATEWAY_DIR/caddy-sites`, 443, `gateway`) | |
| `DIABLO_IMAGE` | Which image to run. `deploy.sh` sets it for every deploy, so leave it unset. Unset, it is `diablo:current`, the image of the last good deploy | |

The compose file also forces three values, whatever `.env` says:

- `TRUST_PROXY=true`, because Caddy is always in front.
- `ALLOWED_ORIGINS` empty, because the UI is the same origin.
- `WORKER_ENABLED=true`, because the index worker runs inside the app process and webhooks only queue jobs for it.

It sets `DIABLO_ENV=production`, so a failed migration at start-up stops the app.

All the settings the app itself reads are in `backend/src/config.py`; `backend/.env.example` lists them. These are the ones to know:

| Name | What for | Default or note |
|---|---|---|
| `GATEWAY_URL` | Model calls | `http://localhost:8100/v1` when unset; the mock model in the dev compose. Set empty, there is no gateway (below) |
| `GATEWAY_KEY` | Bearer key for the gateway | From the gateway |
| `GATEWAY_CONNECT_TIMEOUT_S`, `GATEWAY_FIRST_TOKEN_TIMEOUT_S` | When a gateway call counts as failed | 3 and 30 |
| `DIRECT_LLM_URL` | Fallback base URL | The Hugging Face router |
| `FALLBACK_MAX_PER_MINUTE` | Global cap on direct calls, which is the cap on all model calls when `GATEWAY_URL` is empty | 20, counted per process over a rolling minute |
| `MODEL_BUSY_RETRY_AFTER_S` | Wait told to the visitor on `model_busy` | 20 |
| `VOICE_TURN_DEADLINE_S` | Longest a voice turn may take before a short spoken line | 20 |
| `TRUST_PROXY` | Use the rightmost public `X-Forwarded-For` address as the client address | `true` behind Caddy (forced in the prod file), `false` locally |
| `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION` | Vector store | The Qdrant container; collection `diablo_index_v2` from `config.yaml` |
| `RETRIEVAL_TOP_K` | Chunks retrieved per question, 1 to 20 | 6 |
| `DATABASE_URL` | Postgres | The Postgres container |
| `ALLOWED_ORIGINS` | Other sites whose pages may call the API from a browser | Empty on the VM. Never `*` |
| `GIT_SHA` | Version on the status page and in `diablo_build_info` | Baked into the image. `dev` in an image built without it, and the git commit when the app runs without Docker |
| `LOG_LEVEL` | Log level | INFO |
| `PORT` | Only for `python main.py`. The image always listens on 8200 | 8200 |
| `WORKER_ENABLED`, `WORKER_POLL_S`, `INDEX_MAX_ATTEMPTS` | Index worker | true, 5 s, 5 |

With `GATEWAY_URL` set empty, every model call goes to the direct provider, under the cap of `FALLBACK_MAX_PER_MINUTE`.

## A new server from zero

1. Create the VM and set the gateway up first ([its DEPLOYMENT.md](https://github.com/Raghavendra1729-cell/llm-gateway/blob/main/docs/DEPLOYMENT.md#a-new-server-from-zero)). That installs Docker, Caddy, the shared networks and `/usr/local/bin/vm-deploy`. Point the DuckDNS name of Diablo at the same address.
2. Run this repo's `scripts/vm-setup.sh` with `REPO_URL=https://github.com/Raghavendra1729-cell/Diablo.git`. It makes sure the networks and folders exist, clones the repo into `/srv/diablo` and prints the remaining steps.
3. Make a key pair for this repo only (`ssh-keygen -t ed25519 -f diablo-deploy -C gh-deploy-diablo`). The public half goes into `authorized_keys` as shown under [Credentials](#credentials), the private half into the `production` environment in GitHub, with the other secrets and `PUBLIC_URL`.
4. Create `/srv/diablo/.env` from `.env.example` with the values under [Settings](#settings), then `chmod 600 .env`. The secrets are not in git, so keep a copy of this file somewhere safe.
5. First deploy by hand: `cd /srv/diablo && scripts/deploy.sh <full commit sha> --image ghcr.io/raghavendra1729-cell/diablo:sha-<full commit sha> --allow-empty-index`. The flag is needed once, because `/ready` answers 503 while the index is empty.
6. If there is a dump, restore it ([OPERATIONS.md](OPERATIONS.md#backups-and-restore)). Without one, the next step fills the repo records from `repos.yaml`.
7. Fill the index: `nohup scripts/first-index.sh > first-index.log 2>&1 &`.
8. Install the backup lines from the gateway repo's `ops/crontab.example`.
9. Check `/health`, `/ready` and `/v1/status` on the public host name, then set `DEPLOY_ENABLED` to `true`.

## Deploy and roll back by hand

From my Mac, with the deploy key:

```bash
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org status
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org rollback
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org "deploy <full sha> ghcr.io/raghavendra1729-cell/diablo@sha256:<digest>"
```

`status` prints the state file and the running containers. `rollback` goes back to the `previous` line of `/srv/deploy/diablo.state`, with `--allow-older`, using the `deploy.sh` that is on the host.

From the Actions tab: run **Deploy** with `workflow_dispatch` from `main`, `action` = `deploy` or `rollback`. For a deploy, an empty `sha` means the head of `main` and an empty `image` means the `sha-<commit>` tag on ghcr.io.

On the VM, with my own login, `deploy.sh` can be run directly. This is also how to roll back when I know the target:

```bash
cd /srv/diablo
cat /srv/deploy/diablo.state          # current= and previous=, each "<sha> <image>"
scripts/deploy.sh <full sha> --image ghcr.io/raghavendra1729-cell/diablo:sha-<full sha>
scripts/deploy.sh <older full sha> --image <its image> --allow-older
```

`--allow-older` is what makes a rollback allowed. `--check-proxy` also asks Caddy for `/health` (200) and `/metrics` (404). The history of every deploy and rollback, and of most refusals, is in `/srv/deploy/deploys.log` (UTC time, app, commit, image, result, seconds, commit time), and the output of the last run is in `/srv/deploy/diablo.last.log`.

### When a rollback fails

Exit code 2 means the app may be down. Read `docker compose -f docker-compose.prod.yml logs diablo` and the last log, look for a good image with `docker images ghcr.io/raghavendra1729-cell/diablo`, and start it with `deploy.sh <its sha> --image <ref> --allow-older`. The newest three images are kept on the server for this.

To check the Compose file without starting anything: `docker compose -f docker-compose.prod.yml config -q` (it fails when a required value is missing).

## Migrations

The schema is numbered SQL files in `backend/src/db/migrations`, applied when the app starts and recorded in a `schema_migrations` table. The tables are drawn in [TOOLS_AND_INDEXING.md](TOOLS_AND_INDEXING.md#the-postgres-tables).

A rollback changes the code, not the data, and does not undo a migration:

- `deploy.sh` takes a dump before a deploy that changes that folder. To go back further than that I restore the dump by hand ([OPERATIONS.md](OPERATIONS.md#backups-and-restore)).
- I write a migration so that the previous version still works on the new schema (add first, remove later), because a rolled-back container runs against the database the new one already changed.

## What I ran

On the server:

- **Speed.** The first deploy of a pulled image took 41 s, later ones of either app 6 to 20 s. Building the image on the server, as I did before, took about 5 minutes.
- **Rollback.** Going back to older images worked for both apps, the site stayed healthy, and going forward again worked.
- **Refusals and the lock.** A commit older than the running one was refused, and a Diablo deploy waited for the lock and then went on.
- **The deploy key.** From my Mac, `status` worked. `id`, `ls /; id` and an ssh port forward were refused, and so was the Diablo key asking for the gateway image.
- **A reboot for a new kernel** (December 2026), after I had taken fresh backups and tested them by restoring them. Both sites were ready again within 54 s and all 15 containers came back by themselves.

The first real run also found a bug that my tests with a fake `docker` had passed. The dispatcher checked out the old commit before a rollback, so that commit's older `deploy.sh` ran and did not know `--image`. Now a rollback runs the `deploy.sh` that is on the host.

Reading the scripts again after that, I fixed three more:

- `RepoDigests[0]` on a runner can be the local name. Now the ghcr entry is picked.
- An ssh disconnect could kill a deploy halfway.
- The local `sha-` tag was set before the `GIT_SHA` check.
