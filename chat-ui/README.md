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
npm run preview
```

The built app calls same-origin paths, so the backend serves `dist/`.

## How it looks and why

The idea is "answers with receipts". The answer is the thing a recruiter came for, so it is set as plain serif prose (Source Serif 4) with no bubble around it. The question sits in a dark box on the right. Under each answer there is a short list of the files it came from. Each row says what the source is (his notes, a repository, a repo file or a code window), the line range and the commit, and opens GitHub in a new tab. A long path loses its middle folders before it loses the file name, and my notes, which are read from the checkout, show no commit. The rows are numbered and sit in one bordered list. The rest is quiet: Geist for the interface, Geist Mono for paths and hashes, one blue accent (#1F3FE0), 1px borders and two radii (8px for controls, 14px for boxes). Text colours pass WCAG AA in both themes, and the composer edge has 3:1 against the page.

A reply whose `done` event has a `kind` other than `answer` (a private matter, something my notes do not cover, or an off-topic request) gets a grey box, a line saying which of the three it was and that no sources are listed, and a few starting questions to try instead. A reply saved before `kind` existed counts as an answer. The five example questions sit in the side panel and send themselves into the chat when clicked. Below the `lg` breakpoint, where the panel is hidden, the first three are on the empty page and two more are offered under each answer. The booking question is shown only when `/ready` says `features.booking` is on.

All colours, font sizes and radii are tokens in `src/index.css`. Components use the token names (`bg-surface`, `text-muted`, `rounded-box`), never hex values. The same tokens have a dark set that switches with the system setting; there is no toggle.

Motion is kept to a few places: the first screen and new messages fading in, a thin moving bar while waiting for the first word, the caret while an answer streams, the source rows fading in when they arrive, the side sheets sliding in (with a fading backdrop), and a spinner while checking open booking times. All of them turn off with reduced motion.

States I designed for: waiting for the first word ("Searching his notes and repositories", then "Writing the answer"), stopped by a limit (a yellow notice with the reason, a countdown from `retry_after`, and Ask again once it is over; the end time is saved with the chat, so a reload keeps counting), the model busy, an answer that ran too long, an error with Retry and links to my GitHub and LinkedIn, offline or the server unreachable, a connection that sends nothing for 35 seconds, an answer cut off or stopped (with Ask again), and the server waking up from a cold start (a line above the composer, and the composer stays usable). An answer that hits the length limit keeps its text and gets a short note; the backend marks it with `truncated` on the done event. Only the latest reply can be retried.

The conversation is kept in `sessionStorage` for the tab, so a reload brings it back; New chat clears it. A reply that was still streaming at the reload comes back as stopped. The tab title is the first question of the chat, or Metrics on the metrics page. The page follows a streaming answer until the visitor scrolls up, and then shows Jump to latest.

If the status payload has `features.voice_number`, the side panel shows the number as a phone link and calls it experimental. Without it, nothing is shown.

Booking opens on the first day with free slots, and the date can always be changed. Times are IST; a visitor in another time zone also sees the slot on their own clock. After the form is sent the server repeats the details and a button says yes to them. Nothing is booked before that.

Under each answer one line gives the repos searched, the sources used, the live lookups, and the times for search, first word and total, all from the `done` event of that answer. A part that did not happen is left out, and a reply the server gave without the model says so. An older saved reply has no such line. The trace drawer shows every passage the model was given and marks the ones listed as sources. A step it has no name for appears under the name the server sends.

The side panel on the right lists what Diablo can do, the example questions, the links to the metrics page and the projects, a sentence on the limits, and the voice line when configured. All fixed links are in `src/lib/links.ts`. Below the `lg` breakpoint the panel opens from the Guide button in the header. On `/`, `/v1/status` is fetched once for the voice number. The metrics page is at `/status`. Each section starts with one sentence made from the data, and the rest of its numbers open below it. Every number comes from the API; a missing one shows as a dash or "not measured yet". There are two charts, answers per day and seconds per answer, both plain HTML and CSS in one component (`ColumnChart`), with a table under each. The "Live metrics" link shows only when `/v1/status` has `features.live_metrics_url`.

The metrics page, the trace drawer and the markdown parser are separate files that load when needed, so the first screen does not wait for them. A deploy removes the files of the old build. A tab that was open before it then shows a short notice with Reload in place of the missing part, and the chat stays; an answer is shown as plain text without the parser. The metrics page first tries one reload by itself (`src/lib/lazyPart.ts`). On `/status`, `/v1/status` and `/v1/index/status` refresh every 60 s and `/v1/live` every 5 minutes, only while the tab is visible (`src/lib/polling.ts`). `/ready` is polled every 5 s while starting or unreachable and every 60 s once ready.

## Layout

- `src/api/` the only code that calls `fetch`: client, chat (SSE stream), trace, calendar, status, types
- `src/lib/` SSE parser, the chat message model and stream event handling (`chatMessage.ts`), errors, history, `sessionStorage` persistence, response and source validation, source sorting, suggestions, limits, links, tool and provider names, polling intervals, page titles, URLs, formatting
- `src/hooks/` chat stream, shared polling (`useFetched`), readiness, status, live profiles, index status, calendar, copy, document title
- `src/components/` layout, header, error boundary, chat (messages, source list, composer), the side sheet, trace drawer, side panel (what Diablo can do, example questions, project links, voice line), booking form, one file per section of the metrics page
- `src/pages/` ChatPage and StatusPage

## Accessibility

Keyboard focus is a 2px accent outline everywhere. Enter sends, Shift+Enter adds a line, Escape stops a streaming answer, and New chat puts focus back in the composer. The keyboard hint is hidden on touch screens. The trace drawer and the mobile "Guide" sheet are dialogs: focus moves in, Tab stays inside, Escape closes, and focus goes back to the button that opened them. Screen readers get one polite live region that says the stage and then "Answer ready" (or the error), instead of the whole token stream. Inputs are 16px so phones do not zoom in on focus. The page uses `100dvh`, the viewport resizes with the on-screen keyboard, and the composer and sheets keep clear of the phone's safe areas.
