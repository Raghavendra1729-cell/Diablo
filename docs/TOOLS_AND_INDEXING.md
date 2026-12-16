# Live tools and indexing

Two things feed the answers. The index holds what I wrote and what is in my repos, and it is only as new as its last indexing. The live tools read my coding profiles and GitHub at the moment of the question. Anything that changes often (ratings, problems solved, recent work) comes from the tools, not from the index.

## The three live tools

| Tool | Source | What it returns |
|---|---|---|
| `get_cp_profiles` | Codeforces official API, LeetCode GraphQL, AtCoder history JSON plus the kenkoooo API, CodeChef profile page | per site: rating, max rating, rank, problems solved where the site shows it, contests, my 5 latest submissions where there is a source |
| `list_my_repos` | GitHub API | my public repos by last push (forks left out), with the total count |
| `get_repo_activity` | GitHub API | one repo: last 5 commits, top languages, stars, description, last push |

CodeChef has no API, so I read two numbers out of the profile page with a regex. If the page changes or blocks the server, that site shows as unavailable and the others still answer. The handles and the GitHub owner come from settings (`CODEFORCES_HANDLE` and so on), never from the visitor. A tool argument can only pick a site or a repo name from my own list.

## When the bot calls them

First a small router on the server (`src/tools/live_router.py`) looks at the question and the one before it. If it is about ratings, contests, submissions or problems solved, or what I am building now, or the recent activity of a repo it can name, the server runs the tool itself and puts the result first in the context as LIVE DATA. For a coding-profile question it also drops my old profile notes from the context. The model can still call a tool itself when the router missed the question. The prompt says live numbers come only from LIVE DATA, and if a source could not be read the bot says "I couldn't fetch <site> right now" and gives no number.

## Caching, and why

- Coding sites: 10 minutes. Ratings change a few times a month and the sites are not mine to hammer.
- GitHub: 5 minutes. Without a token GitHub allows 60 calls an hour.
- A failed fetch: 1 minute, so an outage is not retried for every visitor.
- One fetch at a time per source: a burst of visitors makes one upstream call.
- 5 second timeout per request, because the VM is small.

Every result carries its source and the time it was fetched, in IST.

## What the site shows

`GET /v1/live` returns the same cached data (profiles and the latest push) and makes no extra calls. `GET /v1/status` is built once per 30 seconds and has answer counts, tool calls and success rate for 7 days, the last tool-use eval if `eval/results/tool_use.json` exists, and the number of webhooks received.

## Indexing

- First fill: `repos.yaml` lists the repos, and `scripts/first-index.sh` indexes each one at its head.
- Pushes: a GitHub push webhook queues one job for that repo. If one is already queued it is not queued twice, and the worker merges queued jobs. A push only re-indexes the files that changed.
- New repos: a personal account has no "repo created" webhook, so once an hour the worker lists my public repos and adds any non-fork, non-archived repo created after `DISCOVER_REPOS_SINCE`. Older repos I chose not to index stay out.
- Missed pushes: in the same hourly pass the worker queues a job for any indexed repo that was pushed after it was last indexed.
- Nothing re-indexes everything on a timer, and the worker runs one job at a time.
- Webhooks are registered from my machine with `backend/scripts/register_webhooks.py`, because the token on the server has no hook scope.
- Each answer that uses repo context also gets an INDEX INFO line, so the bot can say which repo it read and when that was indexed.

## Indexing by hand

- Add or change a repo: `POST /admin/repos` with `X-Admin-Key`, body like `{"full_name": "me/repo"}`. A new repo gets a full index job.
- Index a repo again: `POST /admin/reindex` with `{"repo": "me/repo"}`.
- Fill an empty index: `scripts/first-index.sh`, which is safe to run again.

On 2026-12-17 I removed ratings, solved counts and project lists from `backend/data` and rebuilt the index from scratch, so old numbers cannot clash with live ones.
