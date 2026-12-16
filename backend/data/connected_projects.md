# Sasta Ollama, the LLM gateway and Diablo

These three projects of his work together. The order is Diablo, then the LLM gateway, then Sasta Ollama. The calls go in one direction, one hop at a time:

1. Diablo calls the LLM gateway.
2. The LLM gateway calls Sasta Ollama.
3. Sasta Ollama runs the model on his Mac.

All three speak the OpenAI chat completions format.

## Sasta Ollama

Sasta Ollama is a small LLM inference server for Apple Silicon that he wrote to understand what happens inside tools like Ollama and vLLM. It runs `mlx-community/Qwen2.5-3B-Instruct-4bit` on the Mac's GPU through Apple MLX, with a FastAPI server. The serving part is his own: the prefill and decode loop, a prefix KV cache for repeated system prompts, and continuous batching. Public repo: github.com/Raghavendra1729-cell/sasta-ollama.

How its batching works: one GPU thread runs a loop. It admits the requests that are waiting, reads their prompts (several short prompts in one forward pass, a long prompt in 512-token chunks), then runs one decode step for every active request. Requests join the running batch as soon as their prompt is read and leave when they finish or the client goes away. The next step already runs on the GPU while the CPU sends out the tokens of the last one.

His own batch KV cache: rows are left-padded so they share columns, and each row keeps its own position counter, so a request can join a running batch from position 0 and prefix-cache entries still fit.

Correctness: at temperature 0 a request gives the same tokens alone and in a batch, except where the model's top two choices are within float16 rounding of each other. Tests on a fake model run on the CPU without weights, and a separate set of real-model tests checks same answer alone and in a batch, join, leave, cancel and the openai client.

Other parts: OpenAI-compatible streaming and non-streaming, `usage`, `stop`, `/v1/models`; fields it does not implement, like `tools` or `response_format`, get a 400 that names the field. Bounded batch, queue and context, a 429 with `Retry-After` when the queue is full, cancel on client disconnect, a `/health` that never waits for the GPU, JSON logs with a request id. A React and TypeScript UI on the same port shows every generated token with its top-5 candidates, and a Load page shows the batch filling and emptying live.

Limits he states: batching raises total throughput, not the speed of one request; first come, first served; one model on one Mac, not hosted anywhere. He wrote it to learn how inference servers work. On his own load test (MacBook Air M2, 15 December 2026, two scenarios called `distinct` and `shared-system`) Sasta Ollama gave more total tokens per second and a lower median time to first token than `mlx_lm.server` at every user count in both scenarios. `mlx_lm.server` had shorter longest pauses between streamed chunks at 2 and 4 users in the `distinct` scenario; he thinks a request joining his batch pauses the running ones while its prompt is read, but he did not isolate it. On his long-prompt scenario (`long-burst`: 5, then 8, prompts of about 2,300 tokens sent at once) the result is mixed. He is ahead on total tokens per second at 5 users, on median time to first token at both 5 and 8 users, and on the longest wait at 5 users. `mlx_lm.server` is ahead on total tokens per second at 8 users, on the longest wait at 8 users, and on pauses between streamed chunks at both. The two runs were made about three hours apart, so the state of the Mac may differ, and at 8 users `mlx_lm.server` had a few connection errors. Long prompts sent in a burst are slow on his server.

## LLM gateway

Every model call in his projects goes through his LLM gateway. It takes OpenAI-style chat completion requests with a gateway key, checks the key, applies rate limits and a daily token budget, picks a provider for the model name, streams the answer back, and records the token usage of each request in Postgres. He built it to keep provider keys, rate limits, budgets and failover in one place instead of in each app. It is written in Python with FastAPI, Postgres, Redis and Docker Compose, with a React and TypeScript dashboard. The gateway's repo is public at github.com/Raghavendra1729-cell/llm-gateway, and it is deployed on his Oracle Cloud VM at https://gateway-raghav.duckdns.org, where Diablo calls it.

- Keys: each app gets a `gw_` key and only its sha256 is stored. A key has requests per minute, tokens per minute, a daily token budget and an optional per-user limit.
- Limits: one Lua script in Redis checks all the buckets together and takes from all of them or none. A 429 says which limit was hit and has a `Retry-After`.
- Routing and failover: a model alias (`main`, `small`) maps to an ordered list of providers (Sasta Ollama, the Hugging Face router, mock providers for tests). If a provider fails before the first byte reaches the client, the next one is tried. Providers behind an open circuit breaker are skipped.
- Usage: one row per request in Postgres with tokens, provider, status and timings, written through a bounded queue.
- Dashboard: today's numbers, one lane per provider, keys and budgets, the request log, provider events and refused requests.

## Sasta Ollama endpoints

The endpoints of Sasta Ollama (base URL `http://127.0.0.1:8000`):
- `POST /v1/chat/completions`: chat completions in the OpenAI format, streaming or not.
- `GET /v1/models`: the loaded model.
- `GET /v1/stats`: live batch and cache numbers for the UI and the load test.
- `POST /v1/cache/clear`: empties the prefix cache.
- `GET /health`: liveness; it never waits for the GPU.
- `GET /metrics`: Prometheus metrics.

## LLM gateway endpoints

The endpoints of the LLM gateway (base URL `http://localhost:8100`):
- `POST /v1/chat/completions`: chat completions with a `gw_` key; `model` is an alias such as `main` or `small`.
- `GET /v1/models`: the aliases.
- `GET /v1/status`: the public provider list.
- `GET /health` and `GET /ready`: alive, and Redis plus Postgres answer.
- `GET /metrics`: Prometheus metrics.
- `/admin/keys`, `/admin/usage/summary`, `/admin/refusals`, `/admin/requests`, `/admin/providers`: admin routes behind `X-Admin-Key`.

Token usage comes back in the `usage` field of the chat completion response.

## How Diablo uses them

Diablo calls the gateway with its own gateway key and sends the alias `main` for chat turns. For `main` the gateway tries the Hugging Face router first and Sasta Ollama on his Mac second. The gateway skips a provider it has no credentials for, so which one answers depends on how the gateway is set up: with a Hugging Face token, Hugging Face answers and Sasta Ollama is tried only if that call fails before any text is sent; without one, Hugging Face is skipped and Sasta Ollama answers. His notes do not say which of the two answers today. When the gateway refuses a request with a 429, Diablo shows the visitor how long to wait.
