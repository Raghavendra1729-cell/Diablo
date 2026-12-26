# Live tools and indexing

Two things feed the answers. The index holds what I wrote and what is in my repos. The live tools read my coding profiles and GitHub at the moment of the question. Anything that changes often (ratings, problems solved, recent work) comes from the tools, not from the index.

## The three live tools

| Tool | Source | What it returns |
|---|---|---|
| `get_cp_profiles` | Codeforces official API, LeetCode GraphQL, AtCoder history JSON plus the kenkoooo API, CodeChef profile page | per site: rating, max rating, rank, problems solved where the site shows it, contests, my 5 latest submissions where there is a source |
| `list_my_repos` | GitHub API | my public repos by last push (forks left out), with the total count |
| `get_repo_activity` | GitHub API | one repo: last 5 commits, top languages, stars, description, last push |

CodeChef has no API, so I read two numbers out of the profile page with a regex. If the page changes or blocks the server, that site shows as unavailable and the others still answer. The handles and the GitHub owner come from settings (`CODEFORCES_HANDLE` and so on), never from the visitor. A tool argument can only pick a site or a repo name from my own list.

## When the bot calls them

First a small router on the server (`src/tools/live_router.py`) looks at the question and the one before it. If it is about ratings, contests, submissions or problems solved, or what I am building now, or the recent activity of a repo it can name, the server runs the tool itself and puts the result first in the context as LIVE DATA. The model can still call a tool itself when the router missed the question. The prompt says live numbers come only from LIVE DATA, and if a source could not be read the bot says "I couldn't fetch <site> right now" and gives no number.

## Caching, and why

- Coding sites: 10 minutes. Ratings change a few times a month and the sites are not mine to hammer.
- GitHub: 5 minutes. Without a token GitHub allows 60 calls an hour.
- A failed fetch: 1 minute, so an outage is not retried for every visitor.
- One fetch at a time per source: a burst of visitors makes one upstream call.
- 5 second timeout per request, because the VM is small.

Every result carries its source and the time it was fetched, in IST.

## What the site shows

`GET /v1/live` returns the same cached data (profiles and the latest push) and makes no extra calls. `GET /v1/status` is built once per 30 seconds and has answer counts, tool calls and success rate for 7 days, the last tool-use eval if `eval/results/tool_use.json` exists, and the number of webhooks received.

## What is in the index

Everything searched is prose. There are no code chunks. The text of a source file is kept in the payload of its file card, only to be shown to the model: it is not embedded, and search results leave it out.

| Kind | What | How it is split |
|---|---|---|
| `profile` | My notes in `backend/data/` (stable facts only, live numbers come from the tools) | By headings, then paragraphs, up to 1000 characters with 200 overlap |
| `doc` | `.md` and `.mdx` files of each repo | The same way |
| `file_card` | One per other indexed file (code, config, text): repo, path, language, line count, size, the top-level names a per-language regex finds, and dependencies for `requirements*.txt`, `pyproject.toml`, `package.json` and `pom.xml` | One item per file |
| `repo_card` | One per repo: fork or not, description, languages, dependencies, top-level folders and files, notable files, created date, last commit | Rebuilt after every index of the repo |

The embedded text starts with the short repo name and the path, so a question that names a repo or a file finds it. Every item has an `origin`, `own` or `third_party`. A fork is third party unless `repos.yaml` says `own_work: true`, and so are paths under `third_party_paths` (the persona prompts in Persona-Ai, the cloned pages in WebCloner). Search returns third-party items only when the question names their repo. A repo card is always `own`, so a fork can still be found through its card.

Each answer that uses repo context also gets an INDEX INFO line, so the bot can say which repo it read and when that was indexed.

## How a new repo gets in

By itself. When the app starts and then about once an hour (`REPO_DISCOVERY_EVERY_S`), the worker lists my public repos on GitHub. Each new one that is not a fork, not archived and created after `DISCOVER_REPOS_SINCE` (default 2026-12-17) is added and fully indexed: its docs, a card for every source file and a repo card. From then on, a repo with a webhook is updated right after each push, and one without is caught by the same hourly check. Once the repo is in `backend/repos.yaml`, `backend/scripts/register_webhooks.py` adds the webhook. I can add any other repo by hand ([OPERATIONS.md](OPERATIONS.md#index-repos-and-voice)).

## A push, step by step

1. GitHub sends a push. The webhook reads at most 5 MB, checks `X-Hub-Signature-256`, stores the delivery id (a repeat returns `duplicate`), ignores other branches, deleted branches and unknown or disabled repos, and queues a job in Postgres. If a job for that repo is already queued it answers `already_queued`.
2. The worker, one job at a time, claims the oldest runnable job and marks the other queued jobs of that repo done, because one run to the head covers them all.
3. The push is only a hint. The worker asks GitHub for the head of the default branch and compares it with the last indexed commit. A force push, diverged history, 300 or more changed files, or a missing commit gives a full index. So does a retry after a failed attempt.
4. For each changed file, up to 8 at a time: a changed doc is split again, a changed or added source file gets a new card with its text, and a removed file loses its items. Then the repo card is rebuilt.
5. The repo row gets the new commit and time. The job records how long it took from queued to done, which feeds `push_to_searchable_s` on the status page.

GitHub does not redeliver a failed webhook by itself. So the hourly check also queues a `sweep` job for each indexed repo that was pushed after it was last indexed. Nothing re-indexes everything on a timer.

## When a repo becomes private or is deleted

The index keeps file text, so such a repo has to leave it. The hourly check asks GitHub about each indexed repo that is no longer in my public list. If GitHub says `private`, or answers 404, everything stored for the repo is deleted (items, file text, repo card), the caches in memory are cleared and the repo is switched off. A rate limit, a server error or a timeout means "not known", and removes nothing. So a private repo is gone within about an hour, or within seconds if something is pushed to it, because every index job asks the same question before it reads a file. If GitHub cannot be reached, it takes until the next check that gets an answer. To bring a repo back I enable it by hand ([OPERATIONS.md](OPERATIONS.md#index-repos-and-voice)).

Files that look like a secret by name or by content are never indexed or read ([DECISIONS.md](DECISIONS.md#secrets-are-not-indexed)).
