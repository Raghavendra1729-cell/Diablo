# Diablo chat UI

React 19, Vite, Tailwind v4 and TypeScript. Three routes: `/` (chat), `/match` (a job description) and `/status` (the metrics).

The tests are Vitest with jsdom and Testing Library.

## Commands

```bash
npm install
npm run dev        # http://localhost:5175, proxies /v1, /health, /ready to http://localhost:8200
npm run build      # tsc -b && vite build
npm run lint
npm run typecheck
npm test
npm run preview
```

The built app calls same-origin paths, so the backend serves `dist/`.

## Look

The answer is the thing a recruiter came for, so it is set as plain serif prose (Source Serif 4) with no bubble around it. The question sits in a dark box on the right. Under each answer there is a short list of the files behind it.

- **A source row** says what the source is (his notes, a repository, a repo file or a code window), the line range and the commit, and opens GitHub in a new tab.
  - A long path loses its middle folders before it loses the file name.
  - Files that were read from a checkout (`index-corpus`) show no commit.
  - The rows are numbered and sit in one bordered list.
- **The rest is quiet:** Geist for the interface, Geist Mono for paths and hashes, one blue accent (#1F3FE0), 1px borders and two radii (8px for controls, 14px for boxes).
- **Contrast:** text colours pass WCAG AA in both themes, and the composer edge has 3:1 against the page.
- **Tokens:** all colours, font sizes and radii are tokens in `src/index.css`. Components use the token names (`bg-surface`, `text-muted`, `rounded-box`), never hex values. The same tokens have a dark set that switches with the system setting; there is no toggle.

Motion is kept to a few places, and all of it turns off with reduced motion:

- the first screen and new messages fading in
- a thin moving bar while waiting for the first word
- the caret while an answer streams
- the source rows fading in when they arrive
- the side sheets sliding in, with a fading backdrop
- a spinner while checking open booking times

## The chat

**Replies that are not answers.** A reply whose `done` event has a `kind` other than `answer` (a private matter, something my notes do not cover, or an off-topic request) gets a grey box. It has a line saying which of the three it was and that no sources are listed, and a few starting questions to try instead. A reply saved before `kind` existed counts as an answer.

**Example questions.** The five example questions sit in the side panel and send themselves into the chat when clicked. Below the `lg` breakpoint, where the panel is hidden, the first three are on the empty page and two more are offered under each answer. The booking question is shown only when `/ready` says `features.booking` is on.

**A long paste.** The box takes any text and never cuts it. Over 2,000 characters it shows the count, does not send, and offers to check the text as a job description, which takes it to `/match`.

**Saved in the tab.** The conversation is kept in `sessionStorage` for the tab, so a reload brings it back; New chat clears it. A reply that was still streaming at the reload comes back as stopped. The tab title is the first question of the chat, or the name of the page.

**Scrolling.** The page follows a streaming answer until the visitor scrolls up, and then shows Jump to latest.

**Booking.** The form opens on the first day with free slots, and the date can always be changed. Times are IST; a visitor in another time zone also sees the slot on their own clock. After the form is sent the server repeats the details and a button says yes to them. Nothing is booked before that.

**How an answer was made.** Under each answer one line gives the repos searched, the sources used, the live lookups, and the times for search, first word and total, all from the `done` event of that answer. A part that did not happen is left out, and a reply the server gave without the model says so. An older saved reply has no such line.

The trace drawer shows every passage the model was given and marks the ones listed as sources. A step it has no name for appears under the name the server sends.

### States I designed for

| State | What the visitor sees |
|---|---|
| Waiting for the first word | "Searching his notes and repositories", then "Writing the answer" |
| Stopped by a limit, or the model is busy | A yellow notice with the reason, a countdown, and Ask again once it is over |
| An error | Retry, and links to my GitHub and LinkedIn |
| Offline, or the server is unreachable | A message that says so |
| The connection sends nothing for 35 seconds | The same message as for an unreachable server |
| An answer cut off or stopped | The text so far, with Ask again |
| An answer that hit the length limit | The text and a short note |
| The server waking up from a cold start | A line above the composer, which stays usable |

- The countdown comes from `retry_after`. The end time is saved with the chat, so a reload keeps counting.
- The backend marks an answer at the length limit with `truncated` on the `done` event.
- Only the latest reply can be retried.

## The side panel

It lists what Diablo can do, the example questions, the links to the metrics page and the projects, a sentence on the limits, and the voice line when configured. All fixed links are in `src/lib/links.ts`. Below the `lg` breakpoint the panel opens from the Guide button in the header.

If the status payload has `features.voice_number`, the panel shows the number as a phone link and calls it experimental. Without it, nothing is shown. On `/`, `/v1/status` is fetched once, for this number and for the three facts on the first screen.

## The job match page

It is at `/match`: a box for the text, a button that fills in an example, and the result below.

- **The box** counts up to 8,000 characters. A longer text stays in the box, with a line that says by how much it is too long.
- **While it runs** the three steps are listed, with a button to cancel.
- **The result** has one row per point: the verdict, the reason and up to three source rows, the same as in the chat. What files cannot show stands apart, next to the link to book a call when booking is on.
- **Copy result** gives plain text with the links.
- The text and the last result are kept in `sessionStorage` for the tab, like the chat.

## The metrics page

It is at `/status`. Each section starts with one sentence made from the data, and the rest of its numbers open below it. Every number comes from the API; a missing one shows as a dash or "not measured yet". The page starts with the answer test, and the result of the job match test shows once its result file exists.

- There are two charts, answers per day and seconds per answer. Both are plain HTML and CSS in one component (`ColumnChart`), with a table under each.
- The "Live metrics" link shows only when `/v1/status` has `features.live_metrics_url`.

## Loading and polling

The job match page, the metrics page, the trace drawer and the markdown parser are separate files that load when needed, so the first screen does not wait for them.

A deploy removes the files of the old build. A tab that was open before it then shows a short notice with Reload in place of the missing part, and the chat stays; an answer is shown as plain text without the parser. The metrics page first tries one reload by itself (`src/lib/lazyPart.ts`).

| Request | How often |
|---|---|
| `/v1/status` and `/v1/index/status`, on `/status` | every 60 s |
| `/v1/live`, on `/status` | every 5 minutes |
| `/ready`, starting or unreachable | every 5 s |
| `/ready`, once ready | every 60 s |

The three on the metrics page run only while the tab is visible (`src/lib/polling.ts`).

## Layout

- `src/api/` the only code that calls `fetch`: client, stream (reads server-sent events), chat, match, trace, calendar, status, types
- `src/lib/`
  - the stream: SSE parser, the chat message model and stream event handling (`chatMessage.ts`), errors, response and source validation, source sorting
  - the chat: history, `sessionStorage` persistence, suggestions, limits
  - the rest: links, tool and provider names, polling intervals, page titles, URLs, formatting
- `src/hooks/` chat stream, shared polling (`useFetched`), readiness, status, live profiles, index status, calendar, copy, document title
- `src/components/`
  - layout, header, error boundary and the side sheet
  - chat (messages, source list, composer), trace drawer and booking form
  - match (the form, the steps, the report) and notices (errors and limits, used by both pages)
  - side panel (what Diablo can do, example questions, project links, voice line)
  - one file per section of the metrics page
- `src/pages/` ChatPage, MatchPage and StatusPage

## Accessibility

- **Focus.** Keyboard focus is a 2px accent outline everywhere. New chat puts focus back in the composer.
- **Keys.** Enter sends, Shift+Enter adds a line, Escape stops a streaming answer. The keyboard hint is hidden on touch screens.
- **Dialogs.** The trace drawer and the mobile "Guide" sheet are dialogs: focus moves in, Tab stays inside, Escape closes, and focus goes back to the button that opened them.
- **Screen readers** get one polite live region that says the stage and then "Answer ready" (or the error), instead of the whole token stream.
- **Phones.** Inputs are 16px so phones do not zoom in on focus. The page uses `100dvh`, the viewport resizes with the on-screen keyboard, and the composer and sheets keep clear of the phone's safe areas.
