# Diablo chat UI

React 19, Vite, Tailwind v4 and TypeScript. Two routes: `/` (chat) and `/status`.

The tests are Vitest with jsdom and Testing Library. There is no automated browser test.

## Commands

```
npm install
npm run dev        # http://localhost:5175, proxies /v1, /health, /ready to http://localhost:8200
npm run build      # tsc -b && vite build
npm run lint
npm run typecheck
npm test
```

The built app calls same-origin paths, so the backend serves `dist/`.

## How it looks and why

The idea is "answers with receipts". The answer is the thing a recruiter came for, so it is set as plain serif prose (Source Serif 4) with no bubble around it. The question sits in a small box on the right. Under each answer there is a short list of the files it came from. Each row says what the source is (his notes, a repository, a repo file or a code window), the line range and the commit, and opens GitHub in a new tab. A long path loses its middle folders before it loses the file name, and my notes, which are read from the checkout, show no commit. That list is the one part of the page I let stand out, with a thin blue edge on the left of each row. Everything else is quiet: Geist for the interface, Geist Mono for paths and hashes, one ink blue accent (#2B4ACB), 1px borders and two radii (6px for controls, 12px for boxes). Text colours pass WCAG AA in both themes, and the composer edge has 3:1 against the page.

A reply whose `done` event has a `kind` other than `answer` (a private matter, something my notes do not cover, or an off-topic request) gets a dashed box, a line saying which of the three it was and that no sources are listed, and a few starting questions to try instead. A reply saved before `kind` existed counts as an answer. The five example questions sit in the side panel and send themselves into the chat when clicked. The booking question is shown only when `/ready` says `features.booking` is on.

All colours, font sizes and radii are tokens in `src/index.css`. Components use the token names (`bg-surface`, `text-muted`, `rounded-box`), never hex values. The same tokens have a dark set that switches with the system setting; there is no toggle.

Motion is kept to four places: a pulsing dot while waiting for the first word, the caret while an answer streams, the source rows fading in when they arrive, and the side sheets sliding in. All of them turn off with reduced motion.

States I designed for: waiting for the first word ("Searching his notes and repositories", then "Writing the answer"), rate limited (a yellow notice with the real reason and the wait), the model busy, an answer that ran too long, an error with Retry, offline or the server unreachable, an answer cut off or stopped (with Ask again), and the server waking up from a cold start (a line above the composer, and the composer stays usable). An answer that hits the length limit keeps its text and gets a short note; the backend marks it with `truncated` on the done event. Only the latest reply can be retried.

The conversation is kept in `sessionStorage` for the tab, so a reload brings it back; New chat clears it. A reply that was still streaming at the reload comes back as stopped. The tab title is the first question of the chat, or Status on the status page. The page follows a streaming answer until the visitor scrolls up, and then shows Jump to latest.

If the status payload has `features.voice_number`, the side panel shows "Prefer to talk? Call ..." as a phone link. Without it, nothing is shown.

The side panel on the right has three parts: example questions, a live snapshot of his coding profiles and latest push, and a short list of metrics (answers served, speed, tool calls, index freshness and the two evals). Every number comes from the API and a missing one shows as a dash. `/v1/status` refreshes every 60 s and `/v1/live` every 5 minutes, only while the tab is visible (`src/lib/polling.ts`). Below the `lg` breakpoint the panel opens from the Details button in the header.

## Layout

- `src/api/` the only code that calls `fetch`: client, chat (SSE stream), trace, calendar, status
- `src/lib/` pure functions: SSE parser, the chat message model and stream event handling (`chatMessage.ts`), history, response and source validation, source sorting, URLs, formatting
- `src/hooks/` chat stream, readiness and status polling, index status, calendar, copy
- `src/components/` chat (messages, source list, composer), the side sheet, trace drawer, side panel (example questions, live profiles from `/v1/live`, metrics from `/v1/status`), booking form, status sections
- `src/pages/` ChatPage and StatusPage

## Accessibility

Keyboard focus is a 2px accent outline everywhere. Enter sends, Shift+Enter adds a line, Escape stops a streaming answer, and New chat puts focus back in the composer. The keyboard hint is hidden on touch screens. The trace drawer and the mobile "Details" sheet are dialogs: focus moves in, Tab stays inside, Escape closes, and focus goes back to the button that opened them. Screen readers get one polite live region that says the stage and then "Answer ready" (or the error), instead of the whole token stream. Inputs are 16px so phones do not zoom in on focus. The page uses `100dvh`, the viewport resizes with the on-screen keyboard, and the composer and sheets keep clear of the phone's safe areas.
