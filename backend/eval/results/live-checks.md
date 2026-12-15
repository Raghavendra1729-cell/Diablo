# Live checks, 2026-12-15

Run on my laptop (M2, on mains power) against the connected stack: Diablo on 8200, my gateway on 8100, Sasta Ollama with Qwen2.5-3B-Instruct-4bit on 8000. Each row is one request; times are seconds from sending the request.

## Five visitors at once (web)

Five different questions sent at the same moment from one machine, gateway key with 30 requests a minute per visitor.

| question | first word | done |
|---|---|---|
| What is his LeetCode rating? | 4.82 | 9.73 |
| What is SastaNotebookLm? | 14.19 | 19.92 |
| Does he know FastAPI? | 10.97 | 18.58 |
| What is HostelHub? | 18.52 | 20.23 |
| Where does he study? | 6.94 | 18.92 |

All five answered. The model server batches them, so the later ones wait for their prompts to be read.

## Per-visitor limit (web)

Seven copies of one question at the same moment, gateway key with 5 requests a minute per visitor. Five answered (first word 3.56 to 17.49). Two got the `rate_limited` event after 0.09 s with `retry_after` 12 and the text "You are sending messages too fast. Try again in 12 seconds."

## Voice

Three turns of one call through `POST /chat/completions`, in Vapi's request shape (system message first, `call.id`, `stream: true`, the secret as a Bearer key):

| turn | first word | done |
|---|---|---|
| Hi, what is he studying? | 7.65 | 8.15 |
| What is his LeetCode rating? | 3.45 | 3.72 |
| What did he build with FastAPI? | 4.32 | 4.69 |

All three answered inside the 20 s turn deadline. The third answer was wrong (it called Persona-Ai's FastAPI part the frontend).

Seven turns at once on one call with the 5-a-minute key: five answered, two were spoken "I am getting too many requests, please try again in 12 seconds." with HTTP 200.

## Model server stopped

I stopped Sasta Ollama in the middle of a session. The next two questions got the `model_unavailable` event within 0.04 s: "The model server is down right now, so I cannot answer. Please try again later." No formatting error and no answer from the gateway's mock. After Sasta was started again and had loaded the model, the next question was answered normally (first word 3.56).

## Push to index

A second local Diablo with its own database and collection, GitHub real, signed webhook sent by hand. Repo Multithreaded-Http-Server indexed at an older commit (1575c9c), then a push webhook from 1575c9c to 9a8dcb0:

- The webhook was accepted and queued; the job finished in about 5 s.
- The worker indexed the branch head (0a531bd), not the commit named in the push, as designed. The changed files (README.md, resources/index.html, server.py) carried the head sha, the added resources/about.html was there, and the removed resources/form.html, resources/sample.html and resources/test1.txt had no points left. A search for "about page of the multithreaded http server" returned about.html at the head sha first.
- A wrong signature and a missing signature both got 401. Sending the same delivery id again got `duplicate`.
