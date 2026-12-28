# Live tools and indexing

Two things feed the answers. The index holds what I wrote and what is in my repos. The live tools read my coding profiles and GitHub at the moment of the question. Anything that changes often (ratings, problems solved, recent work) comes from the tools, not from the index.

## The three live tools

| Tool | Source | What it returns |
|---|---|---|
| `get_cp_profiles` | Codeforces, LeetCode, AtCoder, CodeChef | per site: rating, max rating, rank, problems solved, contests, my 5 latest submissions |
| `list_my_repos` | GitHub API | my public repos by last push (forks left out), with the total count |
| `get_repo_activity` | GitHub API | one repo: last 5 commits, top languages, stars, description, last push |

Where the coding numbers come from:

- Codeforces: the official API.
- LeetCode: GraphQL.
- AtCoder: the history JSON plus the kenkoooo API.
- CodeChef: it has no API, so I read two numbers out of the profile page with a regex.

Problems solved and submissions are there only where a site has a source for them. If the CodeChef page changes or blocks the server, that site shows as unavailable and the others still answer.

The handles and the GitHub owner come from settings (`CODEFORCES_HANDLE` and so on), never from the visitor. A tool argument can only pick a site or a repo name from my own list.

## When the bot calls them

1. **The router first.** A small router on the server (`src/tools/live_router.py`) looks at the question and, for a short follow-up, at the ones before it. It repairs small typos in the words it knows. It looks for ratings, contests, submissions or problems solved, what I am building now, or the recent activity of a repo it can name. If it finds one, the server runs the tool itself and puts the result first in the context as LIVE DATA.
2. **The model second.** The model can still call a tool itself when the router missed the question.

The prompt says live numbers come only from LIVE DATA. If a source could not be read, the bot says `I couldn't fetch <site> right now` and gives no number.

## Caching, and why

| What | How long | Why |
|---|---|---|
| Coding sites | 10 minutes | Ratings change a few times a month, and the sites are not mine to hammer |
| GitHub | 5 minutes | Without a token GitHub allows 60 calls an hour |
| A failed fetch | 1 minute | An outage is not retried for every visitor |

There is one fetch at a time per source, so a burst of visitors makes one upstream call. Each request has a 5 second timeout, because the VM is small.

Every result carries its source and the time it was fetched, in IST.

## What the site shows

- `GET /v1/live` returns the profiles and the latest push. It goes through the same caches.
- `GET /v1/status` is built once per 30 seconds. It has answer counts, tool calls and success rate for 7 days, the [answer test](TESTING.md#tools-and-answers-196-questions) from its result file, and the number of webhooks received.

## What is in the index

Everything searched is prose. There are no code chunks. The text of a source file is kept in the payload of its file card, only to be shown to the model: it is not embedded, and search results leave it out.

| Kind | What | How it is split |
|---|---|---|
| `profile` | My notes in `backend/data/` | By headings, then paragraphs, up to 1000 characters with 200 overlap |
| `doc` | `.md` and `.mdx` files of each repo | The same way |
| `file_card` | One per other indexed file (code, config, text) | One item per file |
| `repo_card` | One per repo | One item, rebuilt after every index of the repo |

- **My notes** hold stable facts only. Live numbers come from the tools.
- **A file card** has the repo, path, language, line count, size and the top-level names a per-language regex finds. For `requirements*.txt`, `pyproject.toml`, `package.json` and `pom.xml` it also has the dependencies.
- **A repo card** says whether it is a fork, and has the description, languages, dependencies, top-level folders and files, notable files, created date and last commit.
- **The embedded text** starts with the short repo name and the path, so a question that names a repo or a file finds it.

Every item has an `origin`, `own` or `third_party`:

- A fork is third party unless `repos.yaml` says `own_work: true`.
- Paths under `third_party_paths` are third party too (the persona prompts in Persona-Ai, the cloned pages in WebCloner).
- Search returns third-party items only when the question names their repo.
- A repo card is always `own`, so a fork can still be found through its card.

Each answer that uses repo context also gets an INDEX INFO line, so the bot can say which repo it read and when that was indexed.

Files that look like a secret by name or by content are never indexed or read ([DECISIONS.md](DECISIONS.md#secrets-are-not-indexed)).

## How the index is searched

Two searches look at the same items in different ways, and an item that ranks well in both ends up on top. The rest of the picture is about my notes, which must not be pushed out by code, and about reading the real file.

```mermaid
flowchart TD
  Q["The question. In a<br/>follow-up, the repo<br/>and last questions<br/>go in front of it"]
  Q --> D["Dense search<br/>(bge-small):<br/>best 12"]
  Q --> B["BM25 search<br/>(words):<br/>best 12"]
  D --> F["Rank fusion:<br/>1 / (2 + rank) from<br/>each list, keep<br/>the top 6"]
  B --> F
  F --> N{"One of my notes<br/>in the 6?"}
  N -->|"no"| P["My best note takes<br/>the last place"]
  N -->|"yes"| T{"Is the top item<br/>one of my notes?"}
  P --> T
  T -->|"no"| C["First two file cards<br/>become 80-line<br/>windows of the file"]
  T -->|"yes"| X["Context for<br/>the model"]
  C --> X
```

- Both searches use the same filter: my own work, plus any repo the question names.
- For BM25, names such as `SlidingWindowAlgorithm` are also written out as words.
- A message with three to six questions goes through this one question at a time, up to the notes step.

Each step in words is in [ARCHITECTURE.md](ARCHITECTURE.md#finding-the-context), and why I fuse the lists in Python is in [DECISIONS.md](DECISIONS.md#hybrid-search-with-split-identifiers-fused-in-python).

## How a new repo gets in

By itself. When the app starts and then about once an hour (`REPO_DISCOVERY_EVERY_S`), the worker lists my public repos on GitHub.

- **Which ones.** Each new repo that is not a fork, not archived and created after `DISCOVER_REPOS_SINCE` (default 2026-12-17) is added and fully indexed: its docs, a card for every source file and a repo card.
- **After that.** A repo with a webhook is updated right after each push. One without is caught by the same hourly check.
- **The webhook.** Once the repo is in `backend/repos.yaml`, `backend/scripts/register_webhooks.py` adds it.

I can add any other repo by hand ([OPERATIONS.md](OPERATIONS.md#index-repos-and-voice)).

## A push, step by step

GitHub gets its answer as soon as the job is stored. Everything slow happens later in the worker.

```mermaid
%%{init: {"sequence": {"width": 120, "actorMargin": 20}}}%%
sequenceDiagram
  participant G as GitHub
  participant A as Webhook route
  participant P as Postgres
  participant W as Index worker
  participant Q as Qdrant
  G->>A: POST<br/>/webhooks/github
  Note over A: check the<br/>signature
  A->>P: store delivery id,<br/>queue a job
  A-->>G: 200, queued true
  W->>P: claim the oldest<br/>job that is due
  W->>P: other queued jobs<br/>of the repo: done
  W->>G: is the repo public, what is the head
  W->>G: compare the head with the last indexed commit
  G-->>W: changed files
  loop each changed file, up to 8 at a time
    W->>G: read the file at the head commit
    W->>Q: replace its items
  end
  W->>Q: update the<br/>repo card
  W->>P: job done, new<br/>indexed commit
```

1. **The webhook** reads at most 5 MB, checks `X-Hub-Signature-256`, stores the delivery id and queues a job in Postgres.
   - A repeated delivery returns `duplicate`.
   - Other branches, deleted branches and unknown or disabled repos are ignored.
   - If a job for that repo is already queued it answers `already_queued`.
2. **The claim.** The worker does one job at a time. It claims the oldest runnable job and marks the other queued jobs of that repo done, because one run to the head covers them all.
3. **What changed.** The push is only a hint. The worker asks GitHub for the head of the default branch and compares it with the last indexed commit.
   - A force push, diverged history, 300 or more changed files, or a missing commit gives a full index. So does a retry after a failed attempt.
4. **The files,** up to 8 at a time. A changed doc is split again, a changed or added source file gets a new card with its text, and a removed file loses its items. Then the repo card is rebuilt.
5. **The record.** The repo row gets the new commit and time. The job records how long it took from queued to done, which feeds `push_to_searchable_s` on the status page.

GitHub does not redeliver a failed webhook by itself. So the hourly check also queues a `sweep` job for each indexed repo that was pushed after it was last indexed. Nothing re-indexes everything on a timer.

### The life of an index job

A job is a row in `index_jobs`, and these are the values of its `status`. A retry is not a state of its own: the job goes back to `queued` with a later `run_after`.

```mermaid
stateDiagram-v2
  [*] --> queued: push, sweep or full
  queued --> running: worker claims it
  queued --> done: merged or repo<br/>switched off
  running --> done: indexed to the head
  running --> failed: last attempt failed
  failed --> queued: retried by hand
  running --> queued: error or stop
```

- **Retry.** After an error the wait is 30 s and doubles each time. After a GitHub rate limit it is the time the limit resets. The fifth failed attempt ends in `failed`.
- **Stopped or stuck.** A worker that shuts down puts its job back at once. A job that has been `running` for 15 minutes is put back too, or fails if that was its last attempt.
- **Failed at once.** A repo whose file list is too large for one GitHub request fails without a retry. So does a job for a repo that turns out to be private or deleted.
- **By hand.** `POST /admin/jobs/{id}/retry` puts a failed job back with its attempts at 0.

## When a repo becomes private or is deleted

The index keeps file text, so such a repo has to leave it. The hourly check asks GitHub about each indexed repo that is no longer in my public list.

- **GitHub says `private`, or answers 404:** everything stored for the repo is deleted (items, file text, repo card), the caches in memory are cleared and the repo is switched off.
- **A rate limit, a server error or a timeout** means "not known", and removes nothing.

So a private repo is gone within about an hour, or within seconds if something is pushed to it, because every index job asks the same question before it reads a file. If GitHub cannot be reached, it takes until the next check that gets an answer. To bring a repo back I enable it by hand ([OPERATIONS.md](OPERATIONS.md#index-repos-and-voice)).

## The Postgres tables

There is one foreign key: a job belongs to a repo. A webhook delivery only carries the name GitHub sent, because it is stored before I know whether that repo is indexed.

```mermaid
erDiagram
  repos ||--o{ index_jobs : "repo_id"
  repos |o..o{ webhook_events : "same name, no foreign key"
  repos {
    serial id PK
    text full_name UK
    text[] include_paths
    text[] third_party_paths
    bool own_work
    bool enabled
    text indexed_sha
    timestamptz indexed_at
    text status "pending, indexing, ok, failed"
    text last_error
  }
  index_jobs {
    bigserial id PK
    int repo_id FK
    text kind "push, sweep, full"
    text status "queued, running, done, failed"
    int attempts
    timestamptz run_after
    timestamptz locked_at
    text head_sha
    text error
    int files_changed
    int chunks_upserted
    int chunks_deleted
    timestamptz created_at
    timestamptz finished_at
  }
  webhook_events {
    bigserial id PK
    text delivery_id UK
    text event
    text repo_full_name
    timestamptz received_at
  }
```

`traces` stands alone. It has one row per chat request, failed ones too, and no message text:

```mermaid
erDiagram
  traces {
    text request_id PK
    text channel "web, voice"
    jsonb stages "name and ms of each step"
    jsonb chunks "what the model was given"
    jsonb tools "name, ok, ms"
    text provider "gateway, direct"
    bool fallback
    int first_token_ms
    int total_ms
    text error
    timestamptz created_at
  }
```

`schema_migrations` (`version`, `applied_at`) records which SQL files have run ([DEPLOYMENT.md](DEPLOYMENT.md#migrations)).
