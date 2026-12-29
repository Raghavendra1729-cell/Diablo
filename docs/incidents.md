# Incidents

Things that went wrong, what caused them and what I changed, newest first.

## Hosted model ran out of tokens, and the direct fallback had never worked

- **What happened:** When the gateway started to send `main` to a hosted model that thinks before it answers, a long answer stopped in the middle of a sentence and some questions got no text at all. With the gateway down, the visitor got `model_unavailable` instead of an answer from the direct fallback.
- **Cause:** The thinking counts against `max_tokens`, and at 600 it sometimes used all of it. The fallback asked the router for one fixed provider, novita, which does not serve this model there, so the router answered `model_not_supported`. It was the first time the fallback ran for real, and it did not log why it failed.
- **What I changed:** `max_tokens` is 2,000 on the web, and three tries of the same long question all finished. The fixed provider is gone, a direct call that fails logs the reason, and with the gateway down the direct path answered a real question.

## The test suite wiped the live database

- **What happened:** I ran the integration tests while the whole stack was running. The tests reset the database they are given, and that was the one of the running backend. Its traces, repos and jobs were gone.
- **Cause:** The tests use `DATABASE_URL`, and its default is the Postgres of the Compose file on port 5434, the same one the backend uses.
- **What I changed:** The tests get a throwaway Postgres container, and they always use a database whose name ends in `_test` ([TESTING.md](TESTING.md#test-suites)).

## Knowledge files said things the repos did not support

- **What happened:** I asked questions a recruiter would ask, and some answers made something up.
- **Cause:** Part of it was my own notes. They had a CGPA, gzip support and a number of tools that my resume and my repos did not back up, and projects without a public repo, which nobody could check.
- **What I changed:** I corrected these facts to what the repos say and took out the projects without a public repo. When sources disagree `resume.md` wins, and the prompt says so. `highlights.md` is a short summary for vague questions, and I check it by hand.

## Voice turns ran out of time

- **What happened:** With the local 3B model, the voice turns I tried said "I cannot answer right now" or stopped after one word.
- **Cause:** The first word did not come within the limit, which was 10 s then. Without `HF_TOKEN` there was no fallback, so the caller heard that the model is down, which was not true.
- **What I changed:** A slow model is now `model_busy`, with a time to try again. The system prompt stays the same between questions, so the model server can reuse it, and the answer is plain text with no JSON to wait for. After that the voice turns I checked were answered ([live-checks.md](../backend/eval/results/live-checks.md)).

## Answers replaced by "formatting issue"

- **What happened:** Answers that the visitor had already read were replaced at the end by "I encountered a formatting issue. Please try again." Before that, the page got no words until the end, and every answer cost a second model call.
- **Cause:** The model had to put its answer into one JSON object. The 3B model often broke the JSON, and the repair step then threw a finished answer away.
- **What I changed:** The answer is plain text, streamed as it is written. A tool call is one `TOOL: {json}` line that is held back from the visitor. There is no JSON around the answer and no repair step any more.

## An answer that ran for almost two minutes

- **What happened:** A question about the languages I use streamed for almost two minutes on the 3B model, and then showed "formatting issue".
- **Cause:** The model did not stop, so the reply hit the cap of 1,500 tokens and its JSON was cut off. The repair call sent the whole reply again and ran into the cap a second time.
- **What I changed:** The cap on the web became 600 (it is 2,000 now, see the first entry). A reply that hits it stays as it is and is marked as cut off.

## An answer credited someone else

- **What happened:** A question about competitive programming got an answer that cited one of the Scaler mentors, not me.
- **Cause:** My project Persona-Ai is a chatbot that talks as three Scaler mentors. Its prompt files are written in their voice and full of words about DSA and interviews, so they ranked high for questions about how I practise.
- **What I changed:** Every item in the index has an `origin`. The persona files, and the cloned pages in WebCloner, are `third_party`. Search returns them only when the question names their repo, with a label that they are about other people. My first fix, leaving the files out, is gone.

## Qdrant timed out writing a large repo

- **What happened:** Indexing a large repo failed with Qdrant timeouts, although only 8 files were downloaded at a time.
- **Cause:** Only the downloads had that limit. Lookups, embedding and writes to Qdrant ran for every file at once.
- **What I changed:** One limit of 8 files covers the whole work on a file, from the lookup to the write. `test_indexer_concurrency.py` checks it.

## Same index, different eval numbers

- **What happened:** Three runs of the retrieval eval on the same index gave different scores.
- **Cause:** Qdrant merged the two result lists itself and ordered equal scores differently from run to run, so a question near the cut moved in and out.
- **What I changed:** The lists are merged in `retriever.py`, equal scores are ordered by the point id, and the dense search is exact. The eval runs everything twice and records whether the rankings are the same. A gate that fails at random would have trained me to run CI again until it passes.

## Indexing timed out on a repo with many files

- **What happened:** `index-corpus` failed with `httpx.ConnectTimeout` while it downloaded the files of my Portfolio repo.
- **Cause:** Each download opened a connection of its own to raw.githubusercontent.com, and many new ones at once timed out.
- **What I changed:** One client with at most 8 connections, and up to 3 tries with a growing wait.

## Found in the first version: five repos never indexed

- **What happened:** WEB-AUTOMATION-AGENT, SastaNotebookLm, WebCloner, prompt-wars and Persona-Ai were missing from the index of the live site.
- **Cause:** The old code cloned the branch `main`, and these repos use `master`. The clone failed, and the indexing moved on without saying so.
- **What I changed:** No branch name is stored. Every index job asks GitHub for the head of the default branch, and a repo that fails shows as `failed` on `/v1/index/status`.

## Found in the first version: voice timeout never fired

- **What happened:** The voice route had a reply for a slow model, but a test showed that it could never be reached. The caller just kept waiting.
- **What I changed:** A model call has a limit for its first word, a voice turn has a deadline with a spoken line, and errors are spoken too. All of it is tested.

## Found in the first version: readiness lied

- **What happened:** `/ready` said ready while Qdrant was down.
- **Cause:** It counted a local resume file instead of asking Qdrant.
- **What I changed:** `/ready` needs at least one item in Qdrant and an answer from Postgres.
