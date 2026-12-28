# Requirements

## Problem

A recruiter or interviewer wants to know what I have built, and how well, without reading twenty repos. Diablo answers their questions from my resume and my actual code, shows where each answer came from, and books a call.

## Users

| User | What they want |
|---|---|
| Visitor on the website | Ask about my work or check a job description, get a correct answer with its sources, book a call |
| Caller on the phone | The same, by voice (Vapi) |
| Me as developer | Push code and have Diablo know it; ship changes safely |
| Me as operator | See freshness, quality, speed and failures in one place |

## Functional requirements

| ID | Requirement |
|---|---|
| F1 | Answer questions about my repos and resume in web chat, streamed token by token |
| F2 | Show the sources of a web chat answer, each with a link to GitHub at that commit |
| F3 | Say it does not know when the answer is not in the data |
| F4 | Answer by voice through Vapi's custom LLM endpoint (`POST /chat/completions`), only for requests that carry the shared secret |
| F5 | Show free slots and book through Cal.com, in IST, for dates from today up to 60 days ahead |
| F6 | Receive GitHub push webhooks, verified by HMAC signature |
| F7 | Index to the head of the default branch, only what changed; a full index when the history does not line up |
| F8 | Ignore a repeated webhook delivery |
| F9 | Retry failed index jobs with a growing delay and show jobs that keep failing |
| F10 | Keep a per-repo record of the indexed commit and time, find new public repos and catch repos that fell behind with an hourly sweep |
| F11 | Run retrieval evals and an answer check from a question file |
| F12 | Fail the build when holdout retrieval drops under a fixed minimum |
| F13 | Public status page: freshness, eval numbers, latency, gateway health |
| F14 | Per-answer trace: stages, timings, sources, which provider answered |
| F15 | Send model calls through the gateway, and directly to the hosted model if the gateway is down |
| F16 | Catch common prompt injection and off-topic phrasing before any model call |
| F17 | Admin actions: add, change or disable a repo, re-index a repo, list and retry jobs |
| F18 | Read code at the indexed commit when a question needs it, without the model having to call a tool |
| F19 | Never present other people's text (forks, cloned pages, persona prompts) as mine |
| F20 | Check a pasted job description point by point, and show a point as backed only with a link to a file of mine |

More detail on some of them:

- **F2:** a source shows repo, file, lines, commit, kind and whether it is my own work. There are no sources on a refusal or on voice.
- **F5:** it reports "booking unavailable" when no key is configured. Cancel and reschedule use the Cal.com confirmation email, not chat or voice.
- **F7:** changed docs are split again, the cards of changed, added and removed files are updated, and the repo card is rebuilt.
- **F11:** retrieval is hit rate (with intervals) and MRR at top 6, on tune and holdout splits, plus a code read check. The answer check is groundedness and refusals.

## Non-functional requirements (targets)

| ID | Requirement | Target |
|---|---|---|
| N1 | Push to searchable | p95 under 5 minutes |
| N2 | Webhook response time | under 500 ms |
| N3 | Retrieval quality on the holdout questions | hit rate at top 6 at least 0.80 (measured: 0.72, interval 0.55 to 0.84, [TESTING.md](TESTING.md#retrieval-eval)) |
| N4 | Refusal on unanswerable questions | at least 9 in 10 |
| N5 | Web chat first token | p50 under 2 s, p95 under 4 s with the hosted model |
| N6 | Voice reply | no slower than the first version |
| N7 | Duplicate or stale index items after the job for the latest push has run | 0 |
| N8 | Survives the gateway or the worker being down | yes |
| N9 | Security | signed webhooks only, secret files and secret-looking content not indexed, no high or critical findings in the image scan |
| N10 | Cost | no test or CI job calls a real model |

## Scope

My own public repos, one operator. Rate limiting is the gateway's job ([DECISIONS.md](DECISIONS.md#rate-limiting-lives-in-the-gateway-not-in-diablo)). Login, saved conversations and editing or running code are outside it.

## Constraints

- Runs locally with no keys at all: local Postgres, local Qdrant, model calls to a gateway URL.
- Production is one Oracle Cloud ARM VM running Docker Compose: the app, Postgres and Qdrant in separate containers with volumes, behind the gateway's Caddy.
- One Hugging Face token pays for all hosted model calls, so there is a daily budget.
- Voice and booking must keep their request and response shapes.

## Accepted when

1. A push with a new function is answerable within 5 minutes, with a source pointing at that commit.
2. Sending the same webhook twice changes nothing.
3. Shrinking, deleting and renaming a file leave no stale index items.
4. The holdout eval numbers are in the README and a change that hurts retrieval fails CI.
5. Stopping the gateway does not stop answers when a direct key is set.
6. The status page shows real freshness, quality and latency.
7. Voice and booking tests pass.
