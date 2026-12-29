# Deployment

How a commit of this repo gets onto the server, how it comes back off, and how to set it up again from zero. Why I chose this way is in [DECISIONS.md](DECISIONS.md#deployment).

The gateway repo has the other half. It owns Caddy, the monitoring and `vm-deploy`, the one command that the deploy keys of both apps can run ([its DEPLOYMENT.md](https://github.com/Raghavendra1729-cell/llm-gateway/blob/main/docs/DEPLOYMENT.md)).

Links: [live site](https://diablo-raghav.duckdns.org), [running version](https://diablo-raghav.duckdns.org/v1/status), [CI and deploy runs](https://github.com/Raghavendra1729-cell/Diablo/actions), [container image](https://github.com/Raghavendra1729-cell/Diablo/pkgs/container/diablo).

## The server

Diablo runs on the same machine as the gateway: one free Oracle Cloud VM with 2 ARM cores (Ampere A1), 12 GB of memory and a 50 GB disk, Ubuntu 24.04. That is all of Oracle's free ARM allowance.

| Thing | Value |
|---|---|
| Host name | https://diablo-raghav.duckdns.org, from DuckDNS. The gateway's Caddy serves it with a Let's Encrypt certificate |
| Folders | `/srv/diablo` (this repo), `/srv/deploy` (state, lock, `deploys.log`), `/srv/backups` (database dumps) |
| Compose project | `diablo`, from `docker-compose.prod.yml`: the app, Postgres 16 and Qdrant 1.12.6. None of them publishes a port on the server |
| Image | `ghcr.io/raghavendra1729-cell/diablo`, tags `sha-<commit>` and `main`, public |

The picture with the networks is in [ARCHITECTURE.md](ARCHITECTURE.md#where-it-runs). Backups, logs, monitoring and the memory limits are in [OPERATIONS.md](OPERATIONS.md).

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

1. **Checks.** Six jobs in parallel (`.github/workflows/ci.yml`, also on pull requests): the backend tests, the integration tests with a real Postgres and Qdrant, the [retrieval eval](TESTING.md#the-gate), the UI, the config files and deploy scripts, and a scan of the repo for known holes and secrets.
2. **One image.** When all six are green, CI builds the image on an arm64 runner, because the server is arm64, and scans exactly this image for high and critical findings that have a fix. On a push to `main` it pushes the image and passes on its digest.
3. **The ssh call.** Only for a push to `main`, one deploy at a time, and only when the repository variable `DEPLOY_ENABLED` is `true`. The key can start nothing but `vm-deploy`. That accepts `deploy <sha> <image>`, `rollback` and `status`, and takes only an image of this repo and a commit on `origin/main`.
4. **`deploy.sh` on the server:**
   - It takes a lock, so a gateway deploy and a Diablo deploy never overlap.
   - It pulls the image before it touches anything. It refuses a commit older than the running one, and an image that was not built from this commit.
   - It takes a database dump when `backend/src/db/migrations` changed.
   - It replaces the app container. Postgres and Qdrant keep running.
   - It waits up to 180 s for the health check, asks `/ready` and compares the running version with the commit.
   - If any of that fails, it puts back what was running before.
   - At the end it writes `/srv/deploy/diablo.state`, removes old images except the newest three and the ones a rollback needs, gives Prometheus its token, and puts Diablo's site block into Caddy.
5. **Public check.** The workflow asks the public URL for `/health` (200), `/ready` (200), `/metrics` (404) and `/v1/status` (this commit) for up to 2 minutes. If that fails, it rolls back over ssh and checks again.

A dropped ssh connection does not stop a deploy halfway. The scans run again every Monday, because new holes are found without a commit.

### When a deploy run is red

The step "Deploy over ssh" shows the exit code of `deploy.sh`:

| Exit code | Meaning | What I do |
|---|---|---|
| 1 | The new version failed and the old one is back | Fix the cause and push again |
| 2 | The way back failed too | [When a rollback fails](#when-a-rollback-fails) |
| 3 | Refused before anything was touched | The message says why: a failed pull, a wrong image, an older commit |
| 4 | The new version runs, but its Caddy site or the check through Caddy failed | Fix that, run `scripts/caddy-site.sh` and open the site |

### What a visitor notices

While a deploy replaces the container, nothing answers on its port for about 2 seconds, and the new version needs a few more to load. Caddy keeps the requests that come in meanwhile and tries again until the new version answers, for up to 15 seconds. So a visitor waits a moment and sees no error.

I measured it on 29 December 2026 on my laptop, in a copy of the server with the same images, Caddy files and deploy script. About 10 requests a second (the page, `/health`, a small POST) came in for 20 to 50 seconds around each deploy.

| Three deploys each | Failed before | Failed now | Longest wait now |
|---|---|---|---|
| Nobody is getting an answer | 51 of 808 | 0 of 770 | 9.7 s |
| An answer is running | 290 of 1,275 | 0 of 731 | 7.6 s |

On the live site, before the change, a check once a second had failed 1 of 269 and 1 of 281 times in two deploys.

- **An answer that is running** is finished by the old version, for up to 30 seconds. New requests wait until then, so a visitor can still get a 502 when that takes more than 15 seconds.
- **A question is sent once,** because Caddy tries again only while it cannot connect.
- **When the app is really down,** a visitor waits 15 seconds and then gets a 502.

## Credentials

- **GitHub, `production` environment** (only for `main`): secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` and `DEPLOY_KNOWN_HOSTS` (the line from `ssh-keyscan -t ed25519 <host>`; compare its fingerprint with the Oracle console before saving), and the variable `PUBLIC_URL` (`https://diablo-raghav.duckdns.org`, no trailing slash).
- **On the server, `~/.ssh/authorized_keys`:** `restrict,command="/usr/local/bin/vm-deploy diablo" ssh-ed25519 ... gh-deploy-diablo`. `restrict` turns off port forwarding and a terminal. The app name comes from this line, so the Diablo key cannot deploy the gateway.
- **`/srv/diablo/.env`, mode 600,** has every application secret. `deploy.sh` stops if the mode is not 600. No secret is in git or in the image, and Trivy scans the repo for secrets on every push.

## Settings

Everything the server needs is in `/srv/diablo/.env`. The first six values are required.

| Name | What it is | How to get it |
|---|---|---|
| `ADMIN_KEY` | Opens `/admin` and `/metrics`. Under 32 characters both stay off | `openssl rand -hex 32` |
| `METRICS_TOKEN` | Opens `/metrics` only. Prometheus gets this one. Also at least 32 characters | `openssl rand -hex 32` |
| `POSTGRES_PASSWORD` | Letters and digits only, because it goes into the database URL. Postgres reads it only when its volume is first created | `openssl rand -hex 24` |
| `VISITOR_ID_SALT` | Salt for the hashed visitor id | `openssl rand -hex 32` |
| `GATEWAY_KEY` | The key the gateway gave Diablo | `seed_key` in the gateway container, see [OPERATIONS.md](OPERATIONS.md#with-real-models) |
| `DIABLO_ADDRESS` | The host name Caddy serves | `diablo-raghav.duckdns.org` |
| `COMPOSE_FILE` | `docker-compose.prod.yml`, so that a plain `docker compose` never starts the dev stack by mistake | uncomment it |
| `GITHUB_TOKEN` | 5,000 GitHub requests an hour instead of 60. The first index needs it. Fine-grained, public repos, read only | GitHub settings |
| `GITHUB_WEBHOOK_SECRET` | Signature of the webhooks. Empty turns them off | `openssl rand -hex 32`, the same value goes to GitHub |
| `CAL_API_KEY`, `CAL_EVENT_TYPE_ID` | Booking. It is on only when the key is set and the id is a number | Cal.com |
| `VAPI_SECRET`, `VOICE_NUMBER` | The voice line. Without the secret every call gets 401. The number is only shown on the page | `openssl rand -hex 32`, Vapi |
| `LIVE_METRICS_URL` | Link on the metrics page | The public Grafana dashboard |
| `HF_TOKEN` | Lets Diablo call the Hugging Face router when the gateway is down. Empty on my server | huggingface.co settings |

- `DIABLO_IMAGE` stays unset, because `deploy.sh` sets it for every deploy. The other names in `.env.example` are only for moving things, such as another folder or network.
- `docker-compose.prod.yml` sets four values itself: `TRUST_PROXY=true` (Caddy is always in front), `ALLOWED_ORIGINS` empty (the page comes from the same address), `WORKER_ENABLED=true`, and `DIABLO_ENV=production`, with which a failed migration stops the app.
- `backend/.env.example` lists every setting the app reads, with what it does.

## A new server from zero

1. Create the VM and set the gateway up first ([its DEPLOYMENT.md](https://github.com/Raghavendra1729-cell/llm-gateway/blob/main/docs/DEPLOYMENT.md#a-new-server-from-zero)). That installs Docker, Caddy, the shared networks and `/usr/local/bin/vm-deploy`. Point the DuckDNS name of Diablo at the same address.
2. Run this repo's `scripts/vm-setup.sh` with `REPO_URL=https://github.com/Raghavendra1729-cell/Diablo.git`. It makes sure the networks and folders exist, clones the repo into `/srv/diablo` and prints the remaining steps.
3. Make a key pair for this repo only (`ssh-keygen -t ed25519 -f diablo-deploy -C gh-deploy-diablo`). The public half goes into `authorized_keys` and the private half into the `production` environment in GitHub, as shown under [Credentials](#credentials).
4. Create `/srv/diablo/.env` from `.env.example` with the values under [Settings](#settings), then `chmod 600 .env`. The secrets are not in git, so keep a copy of this file somewhere safe.
5. First deploy by hand: `cd /srv/diablo && scripts/deploy.sh <full commit sha> --image ghcr.io/raghavendra1729-cell/diablo:sha-<full commit sha> --allow-empty-index`. The flag is needed once, because `/ready` answers 503 while the index is empty.
6. If there is a dump, restore it ([OPERATIONS.md](OPERATIONS.md#backups-and-restore)). Without one, the next step fills the repo records from `repos.yaml`.
7. Fill the index: `nohup scripts/first-index.sh > first-index.log 2>&1 &`.
8. Install the backup lines from the gateway repo's `ops/crontab.example`.
9. Check `/health`, `/ready` and `/v1/status` on the public host name, then set `DEPLOY_ENABLED` to `true`.

To check the Compose file without starting anything: `docker compose -f docker-compose.prod.yml config -q`.

## Deploy and roll back by hand

From my Mac, with the deploy key:

```bash
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org status
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org rollback
ssh -i <path to the diablo deploy key> <deploy user>@diablo-raghav.duckdns.org "deploy <full sha> ghcr.io/raghavendra1729-cell/diablo@sha256:<digest>"
```

`status` prints the state file and the running containers. The **Deploy** workflow in the Actions tab can do the same `deploy` and `rollback`, from `main`. Without a `sha` it takes the head of `main`.

On the server, with my own login, I can also roll back to any version I know:

```bash
cd /srv/diablo
cat /srv/deploy/diablo.state          # current= and previous=, each "<sha> <image>"
scripts/deploy.sh <full sha> --image ghcr.io/raghavendra1729-cell/diablo:sha-<full sha>
scripts/deploy.sh <older full sha> --image <its image> --allow-older
```

With `--check-proxy` it also asks Caddy for `/health` and `/metrics`. Every deploy and rollback, and most refusals, are a line in `/srv/deploy/deploys.log`, and the output of the last run over ssh is in `/srv/deploy/diablo.last.log`.

### When a rollback fails

Exit code 2 means the app may be down. Read `docker compose logs diablo` and the last log, look for a good image with `docker images ghcr.io/raghavendra1729-cell/diablo`, and start it with `deploy.sh <its sha> --image <ref> --allow-older`.

## Migrations

The schema is numbered SQL files in `backend/src/db/migrations`, applied when the app starts and recorded in `schema_migrations`. The tables are drawn in [TOOLS_AND_INDEXING.md](TOOLS_AND_INDEXING.md#the-postgres-tables).

A rollback does not undo a migration, so I write each one so that the previous version still works on the new schema (add first, remove later). To go back further I restore the dump that `deploy.sh` took before ([OPERATIONS.md](OPERATIONS.md#backups-and-restore)).

## What I ran

On the server:

- **Speed.** The first deploy of a pulled image took 41 s, later ones of either app 6 to 20 s. Building the image on the server, as I did before, took about 5 minutes.
- **Refusals, the lock and rollbacks.** A commit older than the running one was refused, a Diablo deploy waited for the lock and then went on, and both apps went back to an older image and forward again while the site stayed healthy.
- **The deploy key.** From my Mac, `status` worked. `id`, `ls /; id` and an ssh port forward were refused, and so was the Diablo key asking for the gateway image.
- **A reboot for a new kernel** (December 2026), after I had taken fresh backups and tested them by restoring them. Both sites were ready again within 54 s and all 15 containers came back by themselves.

The first real run also found a bug that my tests with a fake `docker` had not: a rollback checked out the old commit first, so that commit's older `deploy.sh` ran and did not know `--image`. Now a rollback runs the `deploy.sh` that is on the host.
