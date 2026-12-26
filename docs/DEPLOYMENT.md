# Deployment

How a commit of this repo gets onto the VM, how it comes back off, and what I did and did not test. The app itself is in [ARCHITECTURE.md](ARCHITECTURE.md), day-to-day running (metrics, backups, logs, failures) is in [OPERATIONS.md](OPERATIONS.md), and why I chose this way is in [DECISIONS.md](DECISIONS.md#deployment).

The gateway repo has the other half of this: it owns Caddy, the Prometheus and Grafana stack, the VM setup script and `ops/vm-deploy`, the script that both apps' deploy keys run. Its repo is https://github.com/Raghavendra1729-cell/llm-gateway.

## Links

- Live site: https://diablo-raghav.duckdns.org
- Running version, index and eval numbers: https://diablo-raghav.duckdns.org/v1/status
- Health: https://diablo-raghav.duckdns.org/ready
- CI and deploy runs: https://github.com/Raghavendra1729-cell/Diablo/actions
- Container image: https://github.com/Raghavendra1729-cell/Diablo/pkgs/container/diablo
- The LLM gateway every model call goes through: https://gateway-raghav.duckdns.org (code: https://github.com/Raghavendra1729-cell/llm-gateway)

## Environment

One Oracle Cloud Always Free VM in the Hyderabad region: VM.Standard.A1.Flex, 2 OCPU, 12 GB RAM, 50 GB boot volume, Ubuntu 24.04 on arm64, Docker and Compose, a 2 GB swapfile. The account is on Pay As You Go only to avoid "out of capacity" errors. A quota policy called `free-tier-only` caps the A1 shape at 4 cores and 24 GB and block storage at 200 GB, and sets paid compute shapes to zero, and a budget alert exists. Whether Oracle reclaims an almost idle instance on a Pay As You Go account is something I have not verified.

| Thing | Value |
|---|---|
| Public host names | https://diablo-raghav.duckdns.org (this app) and https://gateway-raghav.duckdns.org (the gateway). DuckDNS, free |
| TLS | One Caddy (2.11.9, in the gateway project) serves both names with Let's Encrypt certificates. They are stored in a Docker volume and Caddy renews them about 30 days before expiry. The current ones are valid until 2027-03-16; I have not seen a renewal. HTTP redirects to HTTPS. Headers: HSTS for one year, `nosniff`, a referrer policy, no `Server` header |
| Open ports | 22, 80, 443. From outside I checked that 3001, 9090, 5432, 6379, 6333, 8100 and 8200 are closed |
| Folders | `/srv/gateway` (gateway repo), `/srv/diablo` (this repo), `/srv/deploy` (state, lock, deploy log), `/srv/backups` (database dumps) |
| Compose project | `diablo`, from `docker-compose.prod.yml`: the app, Postgres 16.16 and Qdrant 1.12.6. No container publishes a host port |
| Networks | `edge` (Caddy and the Diablo app only), `monitor` (Prometheus and the Diablo app only), `backend` (this project only, internal) |
| Image | `ghcr.io/raghavendra1729-cell/diablo`, tags `sha-<commit>` and `main`. The package is public: an anonymous pull of `:main` worked |

The picture of all this is under "Where it runs" in [ARCHITECTURE.md](ARCHITECTURE.md#where-it-runs). Diablo calls the gateway through Caddy's internal listener `http://caddy:8081/v1`, not directly, because the gateway trusts `X-Forwarded-For` and must only ever see the one Caddy writes.

## The pipeline

```mermaid
flowchart TD
  A["git push to main"] --> B["CI: tests, lint, eval gate, checks, Trivy repo scan"]
  B -->|any fails| X1["nothing is pushed or deployed"]
  B --> C["image job on an arm64 runner: build once, Trivy on that image"]
  C -->|finding or build error| X1
  C --> D["push to ghcr.io, output the digest"]
  D --> E{"DEPLOY_ENABLED is true?"}
  E -->|no| X2["stop here, image is in the registry"]
  E -->|yes| F["deploy.yml: ssh with the deploy key"]
  F --> G["VM: vm-deploy, then scripts/deploy.sh"]
  G -->|pull fails or image is not this commit| X3["refused, production untouched"]
  G --> H["replace containers, wait for health, smoke test"]
  H -->|fails| R1["deploy.sh rolls back by itself, run is red"]
  H --> I["workflow checks the public URL for about 2 minutes"]
  I -->|fails| R2["workflow rollback step, run is red"]
  I --> J["verified live"]
```

1. **Push.** `git push` to `main`. The same CI also runs on pull requests, but only a push to `main` pushes an image or starts a deploy.
2. **Checks.** `.github/workflows/ci.yml` runs, in parallel: backend (ruff, pytest), integration tests with Postgres and Qdrant services, the retrieval eval gate, the frontend (lint, typecheck, tests, build), a `checks` job (shellcheck on `scripts/*.sh` and the test scripts, the deploy script tests in `tests/deploy/`, `docker compose -f docker-compose.prod.yml config -q` with dummy values, `promtool check rules` on `monitoring/alerts.yml`, `caddy validate` on the site block, actionlint on the workflow files) and a Trivy scan of the repository (dependencies, secrets, Dockerfile). If any of them fails, nothing is pushed.
3. **Build once.** The `image` job waits for all of those. It builds the image on a native arm64 GitHub runner (`ubuntu-24.04-arm`), because the VM is arm64, with `GIT_SHA` baked in. Then Trivy scans that exact image for fixed HIGH and CRITICAL findings.
4. **Push.** On a push to `main` it logs in to ghcr.io with the workflow token, pushes `sha-<commit>` and `main`, and outputs the image digest.
5. **Deploy job.** `ci.yml` calls `.github/workflows/deploy.yml` with the commit and the digest, but only on a push to `main` and only when the repository variable `DEPLOY_ENABLED` is `true`. `deploy.yml` can also be started by hand (see "Deploy and roll back by hand").
6. **ssh.** `deploy.yml` runs in the `production` environment (one deploy at a time, 30 minute timeout), checks its settings, and connects with the repo's own deploy key against a pinned host key (`StrictHostKeyChecking=yes`). The key can only run one forced command on the VM: `vm-deploy diablo`.
7. **Dispatcher.** `vm-deploy` accepts only `deploy <40 hex sha> <image>`, `rollback` and `status`. It insists the image is `ghcr.io/raghavendra1729-cell/diablo` by digest or by `sha-` tag, takes a per-app lock, fetches, requires the commit to be on `origin/main` and the working tree to be clean, checks the commit out (not for an older commit, see below) and starts `scripts/deploy.sh <sha> --image <image>`.
8. **deploy.sh.** In order:
   1. Takes a host-wide lock (`/srv/deploy/deploy.lock`, waits up to 900 s), so a gateway deploy and a Diablo deploy never overlap. It ignores HUP, so a dropped ssh session cannot kill it halfway.
   2. Refuses a commit older than the running one (exit 3) unless `--allow-older`.
   3. Pulls the image by reference before it touches anything. If the pull fails, or the image's baked-in `GIT_SHA` is not the commit, it refuses (exit 3) and production is untouched.
   4. If `backend/src/db/migrations` differs between the running commit and the new one, it takes a database dump first (`scripts/backup.sh --tag pre-deploy`) and refuses if that fails.
   5. Replaces the containers with `docker compose -f docker-compose.prod.yml up -d --no-build --pull never`. Postgres and Qdrant keep running.
   6. Waits up to 180 s for the app's health check, then runs a smoke test inside the container: `/health`, `/ready`, `/v1/status`, and the version in `/v1/status` must equal the commit.
   7. If any of that fails it rolls back to what was running (the `previous` line of its state file), runs the smoke test again, and exits 1. If the rollback fails too, or nothing was running before, it exits 2.
   8. On success it tags the image `diablo:current`, writes `/srv/deploy/diablo.state` (`current` and `previous`), keeps the last 3 images, adds a line to `/srv/deploy/deploys.log`, writes the Prometheus token and runs `scripts/caddy-site.sh` to put Diablo's site block in Caddy.
9. **Public check.** Back in the workflow, a loop of about 2 minutes asks the public URL for `/health` (200), `/ready` (200), `/metrics` (404), and `/v1/status` (version equals the first 7 characters of the commit). This goes through Caddy and TLS, which the smoke test does not.
10. **If the public check fails**, a `Roll back` step runs `rollback` over ssh and checks the URL again. The run is red either way. **If the rollback itself fails**, the run is red and I fix it by hand (see below).

Exit codes of `deploy.sh`: 0 deployed, 1 failed and rolled back, 2 failed and the rollback failed too, 3 refused with nothing touched, 4 deployed and healthy but a step after it failed. I get 4 when `scripts/caddy-site.sh` fails after a good deploy, or when `--check-proxy` does not get the answers it wants. There is no rollback then. The new version keeps running and the state file names it. I fix what the output says, and for the Caddy site I run `scripts/caddy-site.sh` again. A problem with the Prometheus token or the Prometheus restart is only a `WARN` line and does not change the exit code.

In the workflow, exit 4 makes the `Deploy over ssh` step fail, so the run is red. The `Verify the public URL` step is then skipped. `Roll back` only runs when the verify step failed, so it does not run and the healthy release stays. It also means the workflow did not check the public URL, so I check it myself. I got this from reading `deploy.yml`, not from a run.

## Credentials

- **GitHub, `production` environment:** secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` (the private half of a deploy key made for this repo only) and `DEPLOY_KNOWN_HOSTS` (the VM's host key line from `ssh-keyscan -t ed25519 <host>`; I compare its fingerprint with the Oracle console before saving), and the variable `PUBLIC_URL` (`https://diablo-raghav.duckdns.org`, no trailing slash). The environment's branch policy is `main` only. The repository variable `DEPLOY_ENABLED` (a repository variable, not an environment one) turns the deploy job on.
- **On the VM, `~/.ssh/authorized_keys`:** the public half of that key, pinned to a forced command: `restrict,command="/usr/local/bin/vm-deploy diablo" ssh-ed25519 ... gh-deploy-diablo`. `restrict` turns off port forwarding, a terminal and agent forwarding. The app (`diablo`) comes from this line, not from what the client sends, so the Diablo key cannot deploy the gateway.
- **On the VM, `/srv/diablo/.env`, mode 600:** every application secret. `deploy.sh` stops if the mode is not 600 and never prints a value. It is not in git. The GHCR image holds no secret.
- **No secret in the repo.** `.env.example` has empty values only, and Trivy scans the repository for secrets on every push.

## Settings

Everything the VM needs is in `/srv/diablo/.env`. Copy `.env.example`, fill it in, `chmod 600 .env`. On the VM, uncomment `COMPOSE_FILE=docker-compose.prod.yml` in it, so a plain `docker compose` in that folder can never start the dev stack by mistake. `docker-compose.prod.yml` refuses to start without the first five values below.

| Item | What it is | How to get it |
|---|---|---|
| `ADMIN_KEY` | Opens `/admin` and `/metrics` (header `X-Admin-Key` or `Authorization: Bearer`). At least 32 characters, or both are off (404) | `openssl rand -hex 32` |
| `METRICS_TOKEN` | Bearer token that opens `/metrics` only. Prometheus gets this one, never the admin key. At least 32 characters, or it is ignored | `openssl rand -hex 32` |
| `POSTGRES_PASSWORD` | Letters and digits only, because it goes into the database URL. Postgres reads it only when its volume is first created | `openssl rand -hex 24` |
| `VISITOR_ID_SALT` | Salt for the hashed visitor id | `openssl rand -hex 32` |
| `GATEWAY_KEY` | The key the gateway gave Diablo | `seed_key` in the gateway container, see the README |
| `DIABLO_ADDRESS` | Host name Caddy serves Diablo on; `deploy.sh` checks it is set | `diablo-raghav.duckdns.org` |
| `HF_TOKEN` | Optional. Lets Diablo call the Hugging Face router directly when the gateway is down. Empty on the VM, so there is no direct fallback | huggingface.co settings |
| `GITHUB_TOKEN` | Needed for the first index. 5000 GitHub requests an hour instead of 60. Fine-grained, public repo read only | GitHub settings |
| `GITHUB_WEBHOOK_SECRET` | Optional. Webhook signature. Empty turns webhooks off | `openssl rand -hex 32`; the same value goes in the GitHub webhook |
| `CAL_API_KEY`, `CAL_EVENT_TYPE_ID` | Optional. Booking is on only when the key is set and the id is a number | Cal.com |
| `VAPI_SECRET` | Optional. Voice auth. Without it voice answers 401 | `openssl rand -hex 32` |
| `VOICE_NUMBER` | Optional. The phone number shown in the chat | The Vapi number. It is a value in the VM's `.env`, not in this repo |
| `LIVE_METRICS_URL` | Optional. A public dashboard; the metrics page links to it, and shows no link while it is empty | The address of the public Grafana view |
| `GATEWAY_URL`, `LOG_LEVEL` | Optional. Empty means `http://caddy:8081/v1` and INFO | |
| `EDGE_NETWORK`, `MONITOR_NETWORK`, `GATEWAY_DIR`, `CADDY_SITES_DIR`, `CADDY_HTTPS_PORT`, `GATEWAY_PROJECT` | Only to move things (defaults: `edge`, `monitor`, `/srv/gateway`, `$GATEWAY_DIR/caddy-sites`, 443, `gateway`) | |
| `DIABLO_IMAGE` | Which image to run. `deploy.sh` sets it for every deploy, so leave it unset. Unset, it is `diablo:current`, the image of the last good deploy | |

The compose file also forces `TRUST_PROXY=true`, `ALLOWED_ORIGINS` empty and `WORKER_ENABLED=true` whatever `.env` says: Caddy is always in front, the UI is the same origin, and the index worker runs inside the app process (webhooks only queue jobs for it). It sets `DIABLO_ENV=production`, so a failed migration at start-up stops the app.

All the settings the app itself reads are in `backend/src/config.py`; `backend/.env.example` lists them. These are the ones to know:

| Name | What for | Default or note |
|---|---|---|
| `GATEWAY_URL` | Model calls | `http://localhost:8100/v1` when unset; the mock model in the dev compose. Set it empty to run without a gateway: every call then goes to the direct provider under `FALLBACK_MAX_PER_MINUTE` |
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
| `GIT_SHA` | Version on the status page and in `diablo_build_info` | Baked into the image; `dev` otherwise |
| `PORT`, `LOG_LEVEL` | Server port and log level | 8200 and INFO |
| `WORKER_ENABLED`, `WORKER_POLL_S`, `INDEX_MAX_ATTEMPTS` | Index worker | true, 5 s, 5 |

When the gateway is down and `HF_TOKEN` is set, Diablo calls the Hugging Face router directly under the `FALLBACK_MAX_PER_MINUTE` cap. That cap does not know who is asking. The per-visitor and budget limits, and the `rate_limited` errors a visitor sees, all come from the gateway.

## Set up the VM from nothing

1. Create the VM, allow ingress on 80 and 443 in the subnet's security list and 22 from my IP, and point both DuckDNS names at its address.
2. Set the gateway up first, as its docs say: its `scripts/vm-setup.sh` installs Docker and creates the `edge` and `monitor` networks, and its first deploy starts Caddy.
3. Run this repo's `scripts/vm-setup.sh` with `REPO_URL=https://github.com/Raghavendra1729-cell/Diablo.git`. It makes sure the two networks exist, creates `/srv/deploy` and `/srv/backups`, and clones the repo into `/srv/diablo`. It installs nothing else and prints the remaining steps.
4. Install the dispatcher from the gateway repo: `sudo install -m 755 -o root -g root /srv/gateway/ops/vm-deploy /usr/local/bin/vm-deploy`.
5. Make a key pair for this repo only (`ssh-keygen -t ed25519 -f diablo-deploy -C gh-deploy-diablo`), add its public half to `authorized_keys` with the forced command shown under "Credentials", and put the private half into the `production` environment as `DEPLOY_SSH_KEY`.
6. Create `/srv/diablo/.env` as above.
7. First deploy by hand. The ssh deploy command does not take `--allow-empty-index`, so run it on the VM: `cd /srv/diablo && scripts/deploy.sh <full commit sha> --image ghcr.io/raghavendra1729-cell/diablo:sha-<full commit sha> --allow-empty-index`. The package is public, so no login to ghcr.io is needed.
8. Fill the index: `nohup scripts/first-index.sh > first-index.log 2>&1 &`. `/ready` answers 503 while the Qdrant collection is empty, which is why the first deploy needs the flag. Every later deploy needs `/ready` to be 200.
9. Create the `production` environment in the GitHub repo with the secrets and variable under "Credentials", and set the repository variable `DEPLOY_ENABLED` to `true`.
10. Install the cron lines for backups (see [OPERATIONS.md](OPERATIONS.md#backups-and-restore)).

## Deploy and roll back by hand

From my Mac, with the deploy key (the forced command lets this key do only these three things):

```
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org status
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org rollback
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org "deploy <full sha> ghcr.io/raghavendra1729-cell/diablo@sha256:<digest>"
```

`status` prints the state file and the running containers. `rollback` goes back to the `previous` line of `/srv/deploy/diablo.state`, with `--allow-older`, using the `deploy.sh` that is on the host.

From the Actions tab: run **Deploy** with `workflow_dispatch` from `main`, `action` = `deploy` or `rollback`. For a deploy, an empty `sha` means the head of `main` and an empty `image` means the `sha-<commit>` tag on ghcr.io.

On the VM, with my own login, `deploy.sh` can be run directly. This is also how to roll back when I know the target:

```
cd /srv/diablo
cat /srv/deploy/diablo.state          # current= and previous=, each "<sha> <image>"
scripts/deploy.sh <full sha> --image ghcr.io/raghavendra1729-cell/diablo:sha-<full sha>
scripts/deploy.sh <older full sha> --image <its image> --allow-older
```

`--allow-older` is what makes a rollback allowed. `--check-proxy` also asks Caddy for `/health` (200) and `/metrics` (404). The history of every deploy, refusal and rollback is in `/srv/deploy/deploys.log` (UTC time, app, commit, image, result, seconds, commit time), and the output of the last run is in `/srv/deploy/diablo.last.log`.

If a rollback fails (exit 2), the app may be down. Read `docker compose -f docker-compose.prod.yml logs diablo` and the last log, look for a good image with `docker images ghcr.io/raghavendra1729-cell/diablo`, and start it with `deploy.sh <its sha> --image <ref> --allow-older`. The last three images are kept on the VM for this.

To check the Compose file without starting anything: `docker compose -f docker-compose.prod.yml config -q` (it fails when a required value is missing).

## Migrations

The schema is numbered SQL files in `backend/src/db/migrations`, applied when the app starts and recorded in a `schema_migrations` table. A rollback changes the code, not the data, and does not undo a migration. So `deploy.sh` takes a dump before a deploy that changes that folder, and to go back further than that I restore the dump by hand ([OPERATIONS.md](OPERATIONS.md#backups-and-restore)). I write a migration so that the previous version still works on the new schema (add first, remove later), because a rolled-back container runs against the database the new one already changed.

## What I ran

All on 2026-12-16, on the VM described above.

- The first run of the pipeline on GitHub was green end to end for this repo and the gateway: arm64 build, Trivy on the built image, push to ghcr.io. The packages are public.
- Diablo's deploy of a pulled image took 41 s. The way I did it before, building the image on the VM, took about 5 minutes. Later forward deploys of either app took 6 to 20 s.
- The forced-command key: from my Mac, `status` worked; `id` and `ls /; id` were refused; an ssh port forward was refused ("administratively prohibited"); the Diablo key asking for the gateway image was refused; bad input exited 2.
- A Diablo deploy printed "waiting for the deploy lock" and went on; that is the host-wide lock being taken before every deploy.
- A commit older than the running one was refused with exit 3, for both apps.
- Rollback drill: going back to the old images built on the VM (`diablo-app:<sha>`, `gateway-local:<sha>`) worked for both apps and the site stayed healthy. Going forward again worked. `deploys.log` shows the refusals and the successes.
- Through the live site, a question to Diablo's chat returned an answer with sources. The gateway log shows alias `main` to provider `hf`, no failovers, and the same request id in both services.
- First full index on the VM: 27 repos, 1717 chunks, finished in a few minutes (not timed exactly).
- Backup and restore test on the VM: see [OPERATIONS.md](OPERATIONS.md#backups-and-restore).
- After all of this the VM used 1.3 GB of 11.9 GB RAM (the largest container, Diablo, about 600 MB), no swap, 12 of 48 GB disk, load about 0.3, no restarts and no OOM kills. All containers are `restart: unless-stopped`.

What the real run found that my tests with a fake `docker` did not: the dispatcher checked out the old commit before a rollback, so the old `deploy.sh` ran and did not know `--image`. Now a rollback, or a refused older commit, runs the `deploy.sh` that is on the host. Reviewing the scripts also found and fixed: `RepoDigests[0]` on a runner can be the local name (now the ghcr entry is picked); a rollback to an old image failed the version check (the version is only checked for new images); an ssh disconnect could kill a deploy halfway (HUP is ignored and output goes through `tee`); and the local `sha-` tag was applied before the `GIT_SHA` check (moved after it).

Pushes to `main` have deployed this repo through `deploy.yml` since 2026-12-16: settings check, ssh, verify, with the rollback steps skipped. I have started the workflow by hand only in the gateway repo.

## What this is not

- **Not zero downtime.** One VM and one app container. Every deploy restarts the app container, and requests fail for those seconds.
- **No blue/green, no canary, no staging environment.** The new version takes all traffic as soon as it is up.
- **Not a pull request flow.** I push straight to `main` on a solo repo. Pull requests and branch protection are not enforced. CI still gates the image and the deploy.
- **Rollback is for code.** The Postgres and Qdrant volumes are not rolled back.
- **The images are public.** There is no secret in them, but anyone can pull them.
- **No alert is sent to me.** Alertmanager has no receiver. A failing deploy shows as a red run (GitHub emails me), not as a page.
- **Not tested here:** the Oracle idle-reclaim question above, a certificate renewal, and Diablo's `deploy.yml` started by hand.

## What I would change with more than one machine

- Keep building once and promote the same digest through the stages. That part is already the design; with more machines, every one pulls that digest, and a rollback is deploying the previous digest.
- Put the machines behind a load balancer and bring the new version up next to the old one: blue/green (switch all traffic after the new set passes its checks, keep the old set for a quick switch back) or canary (send a small share, compare the error rate and latency from `/metrics`, then widen).
- Write every migration so that the old code works on the new schema, and remove columns only one release later, because during a rollout both versions run against one database.
- Add a staging environment that gets every commit first, with the same compose file and the same smoke test.
- A receiver for Alertmanager, so alerts reach me instead of waiting on its page.
