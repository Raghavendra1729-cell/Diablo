# Testing

No test or eval run needs a paid model (requirement N10: no test or CI job calls a real model). The model is either faked inside the test or served by `backend/mock_llm.py`, a small OpenAI-format server that answers with the first lines of the context it is given. GitHub, Cal.com and Vapi are faked with respx.

## Test suites

| Suite | Command (in `backend/`) | Needs |
|---|---|---|
| Unit | `.venv/bin/pytest -q -m "not integration"` | nothing |
| Integration | `DATABASE_URL=<throwaway Postgres> .venv/bin/pytest -q -m integration` | A Postgres of its own and Qdrant at `QDRANT_URL` |
| Frontend | `npm test` in `chat-ui/` (Vitest with jsdom and Testing Library) | nothing |

There is no automated browser test: the frontend tests render components in jsdom, and nothing drives the built UI against the running backend in a real browser.

CI also runs ruff check, ruff format --check, eslint, tsc, the eval gate, a `checks` job (shellcheck on `scripts/*.sh`, `docker compose -f docker-compose.prod.yml config -q`, `promtool check rules` on the alert rules, `caddy validate` on the site block, actionlint on the workflow files), a Trivy scan of the repository, and a Trivy scan of the built image that fails on fixed high or critical findings. The image is pushed only after all of them pass ([DEPLOYMENT.md](DEPLOYMENT.md#the-pipeline)).

**Never point the integration tests at a database that matters.** They drop and recreate the `public` schema of `DATABASE_URL`, and the default is the compose Postgres on 5434. I give them a throwaway Postgres container, because I once ran them against the Postgres of the running stack and lost its rows ([incidents.md](incidents.md)). `load_dotenv` also reads `backend/.env`, so a `DATABASE_URL` there is used unless the command line sets one. Qdrant tests use their own `diablo_test_*` collections.

```
docker run -d --rm --name diablo-test-pg -p 5445:5432 -e POSTGRES_USER=diablo -e POSTGRES_PASSWORD=diablo -e POSTGRES_DB=diablo postgres:16-alpine
cd backend && DATABASE_URL=postgresql://diablo:diablo@localhost:5445/diablo .venv/bin/pytest -q -m integration
```

What the unit tests pin down:

- **Output contract.** `test_reply_stream.py`: a `TOOL:` line, or anything that could still become one, never reaches the visitor, and what is shown joined is exactly the final text; a leading `<think>` block is dropped. Tool lines are checked against strict schemas, and a tool the channel does not offer is refused.
- **Chat.** SSE event order, the error events (`rate_limited`, `model_busy`, `model_unavailable`, `internal`), cancelling when the browser goes away, at most two model calls, the fallback sentences, no sources on refusals, `truncated` on a cut-off reply, and that the system prompt is the same for every question.
- **Booking.** `book_meeting` runs only after the exact confirmation and a plain yes; slots in the widget come only from `check_availability`. `test_calendar_api.py` mocks Cal.com: slots in IST, a timezone parameter being ignored, the 60-day window, the cache, the 502 and 503 paths.
- **Voice.** `test_voice_api.py`: stream and non-stream replies, the secret as Bearer or `X-Vapi-Secret`, 401 without it, spoken errors with HTTP 200, bad and oversized input, the turn deadline, nothing spoken twice, and `call.id` trust. `test_vapi_setup.py` checks the assistant the setup script would send. One known bug stays as a strict xfail: the spoken email "john at company dot c o m" is not repaired.
- **Code reading.** `test_code_reader.py` and `test_code_in_chat.py`: only stored repo and path pairs are read, at the indexed sha; the size cap, the secrets filter, the timeout and the cache; the window lands on a named symbol; no read when the top item is a profile chunk; no `read_file` on voice.
- **Retrieval.** The RRF fusion order, identifier splitting for BM25, follow-up rewriting, finding the repos a message names, and that a Qdrant error is raised rather than hidden.
- **Indexing.** File filter (secrets, vendored dirs, size), the prose splitter, file and repo cards (symbols per language, dependencies, forks), the limit of 8 files at a time, GitHub client retries, and indexing `backend/data/` from the checkout.
- **Gateway contract.** `test_llm_client.py`: bearer key, `X-Request-Id`, hashed `user`, fallback on connect error, 5xx, first-token timeout and an empty stream; `model_busy` without a fallback; no fallback on 429 or after the first token; the global fallback cap.
- **Prompts.** `test_prompt_has_no_personal_facts.py` fails if a fact about me (a platform, school, repo or resume project name, or a number from my resume) appears in a system prompt.
- **Scripts.** `test_register_webhooks.py` runs the webhook script against a fake GitHub: create, fix, `--check`, errors.

The integration tests run the real queue against Postgres and real Qdrant collections, with GitHub faked. They cover: signatures, duplicate deliveries, `already_queued`, the 5 MB body cap, other branches ignored, two workers never taking the same repo, merged jobs running to the head, the head GitHub reports winning over the commit the push named, compare that is not found or diverged or behind giving a full index, a retry after a partial write being a full index, backoff, rate-limit waits, stuck jobs, a worker that lost its job being unable to finish it, the sweep (repos pushed after indexing, never indexed, one call per owner, GitHub down), disabling and enabling repos, provenance rules, a file shrinking, deleted, renamed, or turning into a secret, chunk 0 written last, the repo card, and the full path from a signed webhook to `retrieve()` returning the new item with the new sha.

## Retrieval eval

Measured on my laptop CPU, against the pinned corpus in `backend/eval/corpus.yaml` (the repos listed there at fixed commits, plus `backend/data/` of this repo read from the checkout).

```
cd backend
QDRANT_COLLECTION=diablo_eval .venv/bin/python -m src.indexing.cli index-corpus eval/corpus.yaml
QDRANT_COLLECTION=diablo_eval .venv/bin/python -m eval.retrieval
```

The golden set is `backend/eval/golden.yaml`: answerable questions and ones that should be refused. Each is tagged with what it needs (`profile`, `docs`, `code` or `refuse`) and a split (`tune` or `holdout`). I wrote them by reading the repos, each with the file that answers it. The search returns the top 6.

- **Hit rate** is the share of answerable questions with an expected file in the top 6. A code question counts when the right file card, or code from that path, comes back. **MRR** is 1 over the position of the first expected file, averaged. Both come with Wilson 95% intervals, per split and per group.
- **Code read check:** for questions with an expected fact in code, is that fact inside the window that is read? Once with the right card given directly, and once after a normal search.
- **Provenance check:** no question may get a third-party item back unless its repo is named in the question.
- The eval runs the whole set twice and records whether the rankings were identical.

The current numbers are in `backend/eval/results/latest.md`. Headline, holdout: hit rate 0.72 (0.55 to 0.84, n=32), MRR 0.50; code read after search 0.45 (0.26 to 0.66, over all 20 questions with an expected fact, not holdout only). The groups are small (some have fewer than ten questions), so the intervals are wide and I do not read much into a difference of one or two questions.

What I tried on the tune questions and did not keep (two search lanes, a reserved file-card lane, reading a card only when the question shares a term with it) is in `backend/eval/experiments.md`.

### Refusal threshold

`latest.md` also has a table of how many questions would be refused at each top dense score. No threshold separates answerable from unanswerable questions well, so the app does not refuse on score. It leaves refusal to the model with the context in front of it. Whether that works needs a real model run.

### The gate

`backend/eval/thresholds.yaml` holds the holdout hit rate and MRR of the recorded run minus a margin of about three questions. `python -m eval.retrieval` exits 1 when a value is under its minimum, and CI fails on that. It is a regression check: it stops a change from quietly making retrieval worse. It does not say retrieval is good enough. `eval.retrieval` will not write results from a dirty tree unless given `--allow-dirty`.

## Answer eval

```
QDRANT_COLLECTION=diablo_eval .venv/bin/python -m eval.answers --mock
```

This runs every golden question through the real answer path with the mock model. These are not quality numbers: the mock repeats its context, so it is always grounded and almost never refuses. The run proves that retrieval, prompt building, streaming and scoring work together. Real groundedness, fact recall and refusal rate need a run against a real model:

```
GATEWAY_URL=http://localhost:8100/v1 GATEWAY_KEY=... QDRANT_COLLECTION=diablo_eval .venv/bin/python -m eval.answers
```

No real-model answer run exists, so the answer thresholds in `thresholds.yaml` stay at 0 and the answer gate checks nothing. `backend/eval/results/answers.md` is the mock run on the current golden set.

## Not measured

- **Follow-up questions.** `backend/eval/retrieval.py` calls `search_for_answer` on each question alone, without the follow-up `rewrite`. The eval numbers do not say anything about the follow-up change (the repo name and last questions added to a short follow-up). `test_query_rewrite.py` only checks what the rewritten query looks like.
- Answer quality with a real model (above).
- The UI in a real browser. No test opens one.

## Latency

I measured the time to first word through the gateway with the local 3B model, asking 6 questions once ("new") and then again ("repeat"), with top 6 and top 4 chunks. Median time to first word with top 6: 4.72 s new, 4.16 s repeat ([latency-top6.json](../backend/eval/results/latency-top6.json)). With top 4: 2.92 s new, 2.87 s repeat ([latency-top4.json](../backend/eval/results/latency-top4.json)). I kept top 6 because on the tune questions top 4 found the right file less often ([DECISIONS.md](DECISIONS.md)). A repeated question is not a full cache hit because the model server caches the prompt only up to the end of the system message, and the retrieved context is in the user message, so it is read again each time.

To see where the time goes on a running server, `python scripts/speed_check.py --url <url> --label <name>` (from `backend/`) asks four questions three times each and prints the median and range of each part, with the first run of each question apart from the later ones. It takes about 80 seconds and uses the real model.

## Live checks

[live-checks.md](../backend/eval/results/live-checks.md) has the runs on the connected stack. It covers five visitors asking at the same moment, the per-visitor rate limit, three voice turns in Vapi's request shape, and what happens when the model server is stopped.

## Index size

The eval collection `diablo_eval` had 1145 points in the recorded run ([latest.json](../backend/eval/results/latest.json)). I have no timing for a full index in a result file, so I give none.

## Push to searchable

The push flow is tested with GitHub faked. Real webhooks were registered on 2026-12-17; from the first five real pushes (my own pushes to this repo on 2026-12-17), the time from webhook to searchable was p50 5.8 s and p95 37.3 s, as `/v1/status` reported it. Five pushes is a small sample. The status page fills `push_to_searchable_s` once push jobs run.

## Deployment tests

`scripts/deploy.sh` and `scripts/caddy-site.sh` have their own tests in `tests/deploy/`. They are not part of pytest:

```
tests/deploy/run.sh
```

CI runs it in the `checks` job, next to shellcheck on the scripts, `docker compose config` on the production file, `promtool` on the alert rules, `caddy validate` on the site block and actionlint on the workflows.

The test makes a throwaway git repo with three commits and a state folder in a temporary directory and removes them at the end. git, the two scripts, the state file, `deploys.log` and the Caddy site file are real. `docker`, `sudo`, `curl` and `sleep` are stand-ins from `tests/deploy/fake-bin/`. macOS has no `flock`, so there a small one from the same folder is used.

What it covers:

- a good deploy: state file, log line, Caddy site block, Prometheus token file
- refusals with exit 3: older commit, image built from another commit, failed pull, lock held by someone else
- a new container that never gets healthy: rollback and exit 1, and exit 2 when the rollback fails too
- exit 4 when the Caddy site or `--check-proxy` fails after a good deploy, with no rollback
- a rollback with `--allow-older`
- a failing Prometheus restart, which only warns
- `caddy-site.sh`: writes the block, changes nothing on a second run, puts the old file back when validate or reload fails

What it does not cover: real Docker, Compose, Caddy or Prometheus, so it checks what the scripts decide and not that the containers do it. It also does not cover `backup.sh`, `restore-test.sh`, `vm-setup.sh`, `first-index.sh`, the pre-deploy dump for a changed migration, the first switch from an old `diablo-app` image, `--allow-empty-index`, the ssh dispatcher (`ops/vm-deploy` in the gateway repo) or `deploy.yml`.

What else I did on the real machine, and what it showed:

- **Real runs on the VM, 2026-12-16.** The first pull-by-digest deploy of Diablo took 41 s (the old build-on-the-VM way took about 5 minutes). Later forward deploys took 6 to 20 s. A commit older than the running one was refused with exit 3. A Diablo deploy printed "waiting for the deploy lock" and continued.
- **A bug only the real run found.** My earlier tests with a fake `docker` had passed, but on the VM the dispatcher checked out the old commit before a rollback, so that commit's older `deploy.sh` ran and did not know `--image`. Rollback and refused older commits now run the `deploy.sh` that is on the host.
- **Review findings, fixed:** `RepoDigests[0]` on a runner can be the local name instead of the ghcr one; a rollback to an old image failed the version check (it is now only checked for new images); an ssh disconnect could kill a deploy halfway (HUP is ignored and output goes through `tee`); the local `sha-` tag was applied before the `GIT_SHA` check.
- **Rollback drill.** On the VM I rolled both apps back to the images I had built on the VM before (`diablo-app:<sha>`, `gateway-local:<sha>`). The site stayed healthy, and going forward again worked. `/srv/deploy/deploys.log` has the lines.
- **The deploy key.** From my Mac with the Diablo key: `status` worked; `id` and `ls /; id` were refused; an ssh port forward was refused ("administratively prohibited"); asking the Diablo key to deploy the gateway image was refused; wrong input exited 2.
- **Restore drill.** `scripts/restore-test.sh` on the VM restored the newest dump into a throwaway Postgres and the counts fit: `repos` 27, `index_jobs` 30. I did not restore into the live database.
- **Deploys from GitHub.** Pushes to `main` have deployed this repo through `deploy.yml` since 2026-12-16. In the run for `cd01c82` (2026-12-22) the ssh deploy and the public check passed, and the rollback steps were skipped.
- **No record of a run for:** `deploy.yml` started by hand for this repo (I have one for the gateway repo only), a failed public check that triggers the workflow's rollback step, a certificate renewal, and a deploy that changes a migration (the pre-deploy dump).

## Live tools (2026-12-17)

`python -m eval.tool_use --base-url https://diablo-raghav.duckdns.org` asks 26 questions of the live site, 8 seconds apart, reads which tools ran from `/v1/trace/{id}` and the true values from `/v1/live`. Result in `backend/eval/results/tool_use.json` (commit 721ac29): right tool or no tool 26/26, live value present in the answer 9/10, off-topic refused 5/5, p50 1.6 s and p95 2.8 s per answer measured by the client. The one miss was a LeetCode title the tool cut at 40 characters; I raised the cut to 90 afterwards and did not re-run. The questions were written together with the router, so they are not a held-out set. I also checked the parsed ratings against the raw Codeforces, LeetCode, AtCoder and CodeChef responses by hand once.

