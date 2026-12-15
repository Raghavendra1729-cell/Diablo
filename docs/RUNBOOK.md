# Runbook

## Run it locally

With no keys at all:

```
docker compose up -d
```

This starts Postgres (5434), Qdrant (6335), the mock model (8300) and the API with the built UI (8200). The host ports can be changed with `DIABLO_PG_PORT`, `DIABLO_QDRANT_PORT`, `DIABLO_MOCK_PORT` and `DIABLO_PORT`. Then index something. The quickest first run is the pinned eval corpus. It needs no GitHub token.

```
docker compose exec api python -m src.indexing.cli index-corpus eval/corpus.yaml
```

`rebuild --now` (below) indexes the head of every repo in `repos.yaml` instead and records each repo in Postgres. It makes one more GitHub call per repo than `index-corpus` (to find the head), so it can run past the 60 an hour without `GITHUB_TOKEN`.

Open http://localhost:8200. The status page is at `/status`.

For backend work without Docker for the API:

```
docker compose up -d postgres qdrant mock-llm
cd backend
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
GATEWAY_URL=http://localhost:8300/v1 .venv/bin/uvicorn main:app --port 8200 --reload
```

UI dev server, proxied to the API on 8200:

```
cd chat-ui && npm install && npm run dev    # http://localhost:5175
```

## Connected mode (real gateway)

Only config changes. The gateway runs on the host at 8100 and maps the aliases `main` (answers) and `small` (the spoken-email fallback) to real models. Get a key for Diablo from the gateway first (the `seed_key` command in the README; it prints the key, which starts with `gw_`, once). In the gateway `main` is the Hugging Face router first and then Sasta Ollama, and `small` is Sasta Ollama first and then the Hugging Face router.

Everything in Docker (the UI is served by the API on 8200):

```
export GATEWAY_KEY=<diablo key from the gateway>
GIT_SHA=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.connected.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.connected.yml exec api python -m src.indexing.cli index-corpus eval/corpus.yaml   # first time only
```

This points `GATEWAY_URL` at `http://host.docker.internal:8100/v1`, and compose refuses to start if `GATEWAY_KEY` is empty. `--build` matters: without it compose reuses an old `diablo:local` image. To run it next to another copy, give it another project name and ports, for example `-p diablo-check` with `DIABLO_PORT=8210 DIABLO_PG_PORT=5444 DIABLO_QDRANT_PORT=6345 DIABLO_MOCK_PORT=8310`. The mock model container also starts in this mode; nothing calls it. The gateway publishes 8100 on 127.0.0.1 by default (`GATEWAY_BIND` in its compose file). Docker Desktop on macOS reaches that through `host.docker.internal`; on Linux a container cannot reach a port published only on 127.0.0.1, so the gateway would need `GATEWAY_BIND=0.0.0.0` there.

Without Docker for the API and UI, with Postgres on 5434 and Qdrant on 6335 already running:

```
cd backend
GATEWAY_URL=http://localhost:8100/v1 GATEWAY_KEY=<diablo key> .venv/bin/uvicorn main:app --port 8200
cd ../chat-ui && npm run dev    # in a second terminal; http://localhost:5175, proxied to 8200
```

Add `QDRANT_COLLECTION=diablo_eval` to the uvicorn line to answer from the eval collection. Check the wiring at http://localhost:5175/status: the gateway shows `up` with its provider list. If `HF_TOKEN` is also set, Diablo calls the HF router directly when the gateway is down (`direct_models` in `backend/config.yaml`).

## Settings and secrets

All read in `backend/src/config.py`. Everything has a local default except the secrets.

| Name | What for | Where it comes from |
|---|---|---|
| `GATEWAY_URL` | Model calls | Gateway address; default `http://localhost:8100/v1` when unset, the mock in compose. Set it empty to host without a gateway: every call then goes to the direct provider under `FALLBACK_MAX_PER_MINUTE` |
| `GATEWAY_KEY` | Bearer key for the gateway | Gateway admin |
| `GATEWAY_CONNECT_TIMEOUT_S`, `GATEWAY_FIRST_TOKEN_TIMEOUT_S` | When a gateway call counts as failed | Defaults 3 and 30 |
| `HF_TOKEN` | Direct fallback to the HF router; empty turns it off | huggingface.co settings |
| `DIRECT_LLM_URL` | Fallback base URL | Defaults to the HF router |
| `FALLBACK_MAX_PER_MINUTE` | Global cap on direct calls, which is the cap on all model calls when `GATEWAY_URL` is empty | Default 20 |
| `MODEL_BUSY_RETRY_AFTER_S` | Wait told to the visitor on `model_busy` | Default 20 |
| `VOICE_TURN_DEADLINE_S` | Longest a voice turn may take before a short spoken line | Default 20 |
| `VISITOR_ID_SALT` | Salt for the hashed visitor id | Any long random string; must be set in production |
| `TRUST_PROXY` | Use the rightmost public `X-Forwarded-For` address as the client address | `true` behind the Space proxy, `false` locally |
| `VAPI_SECRET` | Voice auth, as `Authorization: Bearer` or `X-Vapi-Secret`; without it voice is always 401 | Any long random string; `vapi_setup.py` puts it in the assistant's model headers |
| `VOICE_NUMBER` | Phone number shown on the status page and in the chat | The Vapi number |
| `CAL_API_KEY`, `CAL_EVENT_TYPE_ID` | Booking; it is on only when the key is set and the event type id is a number (the log says which is missing) | Cal.com |
| `QDRANT_URL`, `QDRANT_API_KEY` | Vector store | Qdrant Cloud |
| `QDRANT_COLLECTION` | Collection name | Default `diablo_index_v2` from `config.yaml` |
| `RETRIEVAL_TOP_K` | Chunks retrieved per question, 1 to 20 | Default 6 from `config.yaml` |
| `DATABASE_URL` | Postgres | Hosted Postgres |
| `GITHUB_TOKEN` | GitHub API (5000 requests an hour instead of 60) | Fine-grained token, public repo read only |
| `GITHUB_WEBHOOK_SECRET` | Webhook signature; empty turns webhooks off | Same value as in the GitHub webhook settings |
| `ADMIN_KEY` | `/admin` routes and `/metrics` | A random string of at least 32 characters (`openssl rand -hex 32`); both are off (404) when it is empty or shorter |
| `ALLOWED_ORIGINS` | Other sites whose pages may call the API from a browser, comma separated | Leave empty on the Space: the backend serves the built UI itself, so the browser calls its own origin, and the dev UI goes through the Vite proxy. Set it only if the UI is hosted on another host, to that page's origin exactly as the browser sends it: scheme and host, a port if it is not the default, no path, for example `https://chat.example.com`. A trailing slash is dropped. Do not use `*` |
| `GIT_SHA` | Version on the status page | Set by the deploy or the compose command; `dev` otherwise |
| `PORT`, `LOG_LEVEL` | Server port and log level | Defaults 8200 and INFO |
| `WORKER_ENABLED`, `WORKER_POLL_S`, `INDEX_MAX_ATTEMPTS` | Index worker | Defaults true, 5 s, 5 |

`backend/.env.example` lists them. Never commit `.env`.

## Add a repo

Add it to `backend/repos.yaml` and run `rebuild`, or at runtime:

```
curl -X POST localhost:8200/admin/repos -H "X-Admin-Key: $ADMIN_KEY" -H 'content-type: application/json' -d '{"full_name":"owner/name"}'
```

Adding or enabling a repo queues one full index. To index one repo in this process instead, `python -m src.indexing.cli index-repo OWNER/NAME` indexes it at the head of its default branch and writes its row in Postgres, and `record-indexed` writes the rows of repos in `repos.yaml` that are in Qdrant but have none. The five repos that are in `repos.yaml` and not in `eval/corpus.yaml` (kyrosaga, Typeahead-System, Khaao, razor_pay-hackathon, CSES-BOOKMARKER) are indexed by `rebuild` or `index-repo`, never by `index-corpus`. Use `third_party_paths` for files that speak as or copy other people, and `own_work: true` for a fork that is my own project.

Then create the webhook. `scripts/register_webhooks.py` creates the push webhook on every repo in `repos.yaml`, or updates an existing one with the current secret (GitHub never shows a stored secret, so this is also how to rotate it), pings it and prints GitHub's last response code. A ping that GitHub did not get a 2xx for counts as failed, and the script exits 1. `--check` creates and changes nothing. It needs `GITHUB_TOKEN` (here a token that may manage webhooks, not the read-only one the server uses), `GITHUB_WEBHOOK_SECRET` and `PUBLIC_URL`:

```
cd backend
GITHUB_TOKEN=... GITHUB_WEBHOOK_SECRET=... PUBLIC_URL=https://<host> .venv/bin/python scripts/register_webhooks.py --check
```

The script is tested against a fake GitHub only; it has never been run against GitHub. The push flow as a whole is built and tested locally with GitHub faked; it has not been deployed, and no real GitHub webhook has been registered.

## Rebuild the whole index

```
python -m src.indexing.cli rebuild          # load repos.yaml into Postgres, queue a full job per repo; the worker runs them
python -m src.indexing.cli rebuild --now    # run them in this process and wait
```

Unchanged files are skipped by their blob sha, so a rebuild of an up-to-date index mostly makes GitHub calls. To start from empty, delete the collection in Qdrant first.

## Voice

```
cd backend
VAPI_API_KEY=... VAPI_SECRET=... PUBLIC_URL=https://<host> .venv/bin/python scripts/vapi_setup.py
```

It creates the assistant (or updates it when `VAPI_ASSISTANT_ID` is set) with `model.url` = `PUBLIC_URL`, `X-Vapi-Secret` in the model headers, and recording off. Set the same `VAPI_SECRET` on the server. No real Vapi call has been made yet.

## Run the evals

See TESTING.md. In short, from `backend/`:

```
QDRANT_COLLECTION=diablo_eval .venv/bin/python -m src.indexing.cli index-corpus eval/corpus.yaml
QDRANT_COLLECTION=diablo_eval .venv/bin/python -m eval.retrieval
QDRANT_COLLECTION=diablo_eval .venv/bin/python -m eval.answers --mock
```

`eval.retrieval` refuses to write results from a dirty working tree unless given `--allow-dirty`. Commit `backend/eval/results/` after a run you trust; the status page shows `latest.json`.

## Tests

Never point the integration tests at a database that matters. They drop and recreate the `public` schema of whatever `DATABASE_URL` names, and the default is the compose Postgres on 5434. `load_dotenv` also reads `backend/.env`, so a `DATABASE_URL` there is used unless the command line sets one. Start a throwaway Postgres and pass its URL:

```
docker run -d --rm --name diablo-test-pg -p 5445:5432 -e POSTGRES_USER=diablo -e POSTGRES_PASSWORD=diablo -e POSTGRES_DB=diablo postgres:16-alpine
cd backend && DATABASE_URL=postgresql://diablo:diablo@localhost:5445/diablo .venv/bin/pytest -q -m integration
```

Qdrant tests use their own `diablo_test_*` collections. See incidents.md for why this matters.

## Re-index one notes file

`index-corpus` re-reads every file under `backend/data/` and deletes points of files that are gone, so to pick up an edit to one note without touching the rest I write that one file with the indexer's own steps (`_local_run`, then `_write_file` for the path) from a short script with `QDRANT_COLLECTION` set to the collection, and check the point count before and after. It replaces that file's chunks and deletes nothing else.

## When something is wrong

| Symptom | Look at | Usual fix |
|---|---|---|
| Answers do not know a recent push | `/v1/index/status`, `GET /admin/jobs?status=failed` | Fix the cause (often the GitHub rate limit or a missing token), then `POST /admin/jobs/{id}/retry`. The daily sweep also queues repos that fell behind |
| Webhook deliveries show 401 on GitHub | The webhook secret on both sides | Make them equal |
| Webhook deliveries show 500 | Postgres | Start it. The next push or the sweep catches up; a redelivery of the same delivery id only returns `duplicate` |
| Voice calls get 401 | `VAPI_SECRET` on the server and in the assistant's model headers | Make them equal; rerun `vapi_setup.py` |
| Status shows gateway down | The gateway, `diablo_llm_fallback_total` in `/metrics` | With `HF_TOKEN`, answers continue through the fallback while the cap lasts. `off` means `GATEWAY_URL` is empty on purpose |
| Visitors see "busy" | The model server is slow to give a first token | Check the model server; `GATEWAY_FIRST_TOKEN_TIMEOUT_S` sets the limit |
| Visitors see "too fast" or a budget notice | The gateway's limits | Raise them in the gateway, not here |
| A request gets 413 | Its size | Request bodies are capped at 1 MB (the webhook at 5 MB); a real chat request is far smaller |
| `/ready` is 503 | The `checks` in its body | Qdrant empty: run `index-corpus` or `rebuild`; Postgres down: start it |
| Booking says unavailable | `features.booking` on the status page, the startup log | Set `CAL_API_KEY` and a numeric `CAL_EVENT_TYPE_ID` |
| One answer looks wrong | `/v1/trace/<request id>` (the id is in the response header and the UI's trace drawer) | Check which items were used |
| A repo answers nothing about one file | Logs for "matches the secrets filter", `diablo_index_secret_skips_total` | The file has something that looks like a key; it is left out on purpose |

## Deploy

`.github/workflows/deploy.yml` pushes to the Hugging Face Space on manual dispatch, or after CI passes on a push to this repo's `main` (never for pull requests). It writes the short sha to `backend/VERSION`, waits until `/v1/status` reports that version, checks `/ready`, and pushes the previous version back if not. One-time setup on GitHub:

1. Settings, Environments: create `production`. Add the secret `HF_TOKEN` there (not as a repo secret), and add yourself as a required reviewer if you want to approve each deploy.
2. Settings, Variables: add `HF_SPACE` (for example `raghav-1729/diablo-ai-agent`).
3. On the Space, set the secrets from the table above. The gateway is not hosted, so set `GATEWAY_URL` empty and `HF_TOKEN` (unset, `GATEWAY_URL` means `localhost:8100`); set `VISITOR_ID_SALT`, `TRUST_PROXY=true`, and `QDRANT_URL`, `QDRANT_API_KEY` and `DATABASE_URL` for a hosted Qdrant and Postgres. Fill that Qdrant before the first deploy (`rebuild --now` with the same `QDRANT_URL` and `DATABASE_URL`): the deploy checks `/ready`, which fails on an empty collection.
4. After the first deploy, check the client address once. Diablo does not log it; it sends a hash of it to the gateway as the `user` field. Send two chat requests from a known IP and one from another network, then look at the visitor ids in the gateway: the first two must match and the third must differ. The Space proxy chain decides what `X-Forwarded-For` holds, and `TRUST_PROXY=true` is only right if its rightmost public address is the visitor's.

`.github/workflows/keep-alive.yml` requests the Space's `/health` once a day.

This workflow has not been run yet, so this version is not deployed.
