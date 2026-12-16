# Incidents

Things that went wrong, what caused them and what I changed, newest first. Most of them come from the same few days of building and testing.

## Hosted model ran out of tokens, and the direct fallback had never worked

- **What happened:** When the gateway started routing `main` to a hosted reasoning model, a long answer stopped mid-sentence and some asks came back with no text. With the gateway unreachable, the visitor got `model_unavailable` instead of an answer from the direct fallback.
- **Cause:** The model's reasoning tokens count against `max_tokens`, and at 600 they sometimes used all of it. The stream ended with finish reason `length` (`truncated: true`) or with no text, and the empty ones went to the direct path. That path pinned the provider novita, which the router does not serve this model on, so it answered `model_not_supported`. It was the first time the fallback was run for real, and it also failed without saying why.
- **What I changed:** Web `max_tokens` is 2000, and three asks of the same long question all finished. The provider pin is gone from `direct_models`, a direct failure now logs its status and short message, and with the gateway down the direct path answered a real question.

## The test suite wiped the live database

- **What happened:** I ran the integration tests while the connected stack was running. The tests reset the schema of the Postgres they were given, and that was the Postgres the running backend used, so its traces, repos and jobs rows were gone.
- **Cause:** The tests use `DATABASE_URL`, and its default is the compose Postgres on 5434, the same one the backend uses.
- **What I changed:** Integration tests get their own throwaway Postgres container, passed with `DATABASE_URL` on the command line ([TESTING.md](TESTING.md), "Test suites"). Nothing in the test code checks this yet, so the rule depends on the command I type.

## Knowledge files said things the repos did not support

- **What happened:** An acceptance test with recruiter-style questions on the connected stack gave answers that made something up.
- **Cause:** Part of it was my own knowledge files. They stated a CGPA, gzip support and a tool count that the resume and the repos did not back up, and listed projects with no public repo, so nothing could be checked against code.
- **What I changed:** `resume.md` is the authority, and the prompt tells the model so when sources disagree. I fixed the CGPA, gzip, tool count and HostelHub facts to what the repos say, removed the projects that have no public repo, and added `highlights.md` as a short summary for vague questions, which I review by hand.

## Voice turns ran out of time

- **What happened:** The voice turns I tried through the gateway with the local 3B model failed: they spoke the "I cannot answer right now" line, or hit the turn deadline after one word.
- **Cause:** The first token did not arrive within Diablo's first-token timeout, which was 10 s then, on gateway calls. With no `HF_TOKEN` there was no fallback, so the turn was reported as the model being down, which was not true.
- **What I changed:** A first-token timeout while the gateway is up is now `model_busy`, which tells the caller when to try again. The system prompt no longer changes between questions, so the model server can reuse its cached prefix, and the answer is plain prose with no JSON to wait through. With the new design the voice turns I checked were answered (see [live-checks.md](../backend/eval/results/live-checks.md)).

## Answers replaced by "formatting issue"

- **What happened:** On the small model, answers that had already streamed to the visitor were replaced at the end by "I encountered a formatting issue. Please try again." Earlier, with the same contract, the web stream sent no tokens at all and every answer cost a second model call.
- **Cause:** The model was asked to answer in one JSON object. The 3B model often wrote plain prose or broke the JSON, and the repair pass then threw away a finished answer.
- **What I changed:** The output contract is plain streamed prose. A tool call is one `TOOL: {json}` line that is held back from the visitor. There is no JSON wrapper, no `response_format` and no repair, and a streamed answer is never replaced.

## An answer that ran for almost two minutes

- **What happened:** A question about which languages I use streamed for almost two minutes on the 3B model, then showed "formatting issue".
- **Cause:** The model did not stop, so the reply hit the old 1500-token cap and the JSON was cut off. The repair call then resent the whole cut-off reply and ran to the cap again.
- **What I changed:** Web `max_tokens` became 600 (it is 2000 now, see the first entry). A reply that stops on the cap is kept as it streamed and marked `truncated: true`; nothing is retried or repaired.

## An answer credited someone else

- **What happened:** A competitive programming question got an answer that cited one of the Scaler mentors, not me.
- **Cause:** My Persona-Ai project is a chatbot that talks as three Scaler mentors. Its prompt files are written in their voice and are full of DSA and interview words, so they ranked high for questions about how I practise.
- **What I changed:** Every indexed item has an `origin`. Persona-Ai's persona files (and WebCloner's cloned pages) are listed under `third_party_paths`, so they are `third_party`. Search only returns third-party items when the question names their repo, and their context label says they are about other people. The first fix, leaving the files out with `include_paths`, is gone.

## Qdrant timed out writing a large repo

- **What happened:** Indexing a large repo failed with Qdrant timeouts, even though downloads were already limited to 8 at a time.
- **Cause:** Only the downloads were limited. Lookups, embedding and writes to Qdrant ran for every file at once.
- **What I changed:** The whole per-file step (lookup, fetch, embed, write) runs under one limit of 8 files. `test_indexer_concurrency.py` checks it.

## Same index, different eval numbers

- **What happened:** Three runs of the retrieval eval on an unchanged index gave different hybrid scores.
- **Cause:** Qdrant's server-side fusion ordered tied scores differently between runs, so a question near the cut moved in and out.
- **What I changed:** Fusion runs in `retriever.py` with a fixed tie-break on the point id, and dense search is exact. The eval now runs the whole set twice and records whether the rankings were identical. A flaky gate would have trained me to rerun CI until it passed.

## Corpus index failed with "Bad file descriptor"

- **What happened:** Indexing the eval corpus stopped partway with a Qdrant client error.
- **Cause:** The local Qdrant container restarted in the middle of the run (another test session restarted it). Its data was on a volume and survived.
- **What I changed:** Nothing in code. I reran it; files already indexed were skipped by blob sha. Noted because the error does not say "Qdrant restarted".

## Indexing timed out on a repo with many files

- **What happened:** `index-corpus` failed with `httpx.ConnectTimeout` while downloading files of the Portfolio repo.
- **Cause:** Each file download opened its own client and TLS connection to raw.githubusercontent.com, and bursts of new connections timed out.
- **What I changed:** Retries with backoff on transport errors (3 attempts), and one pooled client per event loop with at most 8 connections.

## Found in the first version: five repos never indexed

- **What happened:** WEB-AUTOMATION-AGENT, SastaNotebookLm, WebCloner, prompt-wars and Persona-Ai were missing from the production index.
- **Cause:** The old repo list cloned branch `main`; those repos use `master`. The clone failed and the ingest moved on without saying so.
- **What I changed:** No branch is stored. Every index job asks GitHub for the head of the repo's default branch, and a failed repo shows as `failed` on `/v1/index/status`, with the error text on `/admin/jobs`.

## Found in the first version: voice timeout never fired

- **What happened:** The voice route had a fallback reply for a slow model, but a test showed it could never be reached; a slow model just kept the caller waiting.
- **What I changed:** Model calls have a first-token timeout, a voice turn has a deadline with a spoken line, and voice errors are spoken replies. All are tested.

## Found in the first version: readiness lied

- **What happened:** `/ready` said ready while Qdrant was down.
- **Cause:** It counted a local resume file instead of asking Qdrant.
- **What I changed:** `/ready` needs the collection to exist with at least one point and Postgres to answer.
