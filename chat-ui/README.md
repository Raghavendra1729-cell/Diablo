# Diablo chat UI

React 19, Vite, Tailwind v4 and TypeScript. Three pages: `/` (chat), `/match` (a job description) and `/status` (the metrics). The tests are Vitest with jsdom and Testing Library.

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

The backend serves the built files in `dist/`, so the page and the API have the same address.

## Look

The answer is the thing a recruiter came for, so it is plain serif text (Source Serif 4) without a bubble. The question sits in a dark box on the right. Under each answer is a short list of the files behind it.

- **A source row** says what the source is (my notes, a repo, a file or a piece of code), the lines and the commit, and opens GitHub in a new tab.
- **The rest is quiet:** Geist for the interface, Geist Mono for paths and commits, one blue (#1F3FE0), 1px borders and two radii (8px for controls, 14px for boxes). There is little motion, and none for a visitor who has turned it off in the system.
- **Colours** are tokens in `src/index.css`, and components use only their names (`bg-surface`, `text-muted`). The same tokens have a dark set that follows the system. Text passes WCAG AA in both.

## The chat

- **A reply that is not an answer** (a private matter, something my notes do not cover, or off topic) gets a grey box that says which of the three it is, with up to three questions to try instead.
- **Examples.** The side panel has six: five questions that are sent when clicked, and a link to the job match. On a narrow screen, where the panel is hidden, the first three are on the empty page and two more questions under the latest answer. The one about a call shows only when booking is on.
- **A long paste.** The box takes any text and never cuts it. Over 2,000 characters it does not send, and offers to check the text as a job description on `/match`.
- **Saved in the tab.** The chat is kept in `sessionStorage`, so it survives a reload. "New chat" clears it.
- **Scrolling.** The page follows a streaming answer until the visitor scrolls up, and then shows "Jump to latest".
- **Booking.** The form opens on the first day with free times. They are in IST, and a visitor in another time zone also sees them on their own clock. The server repeats what the form sent, and nothing is booked before the visitor presses yes.
- **How an answer was made.** One line under the answer has the repos searched, the sources used, the live lookups and the times. "How this was answered" opens a drawer with the time of each step and every passage the model was given.

What the visitor sees when something goes wrong:

| State | On the page |
|---|---|
| Waiting for the first word | "Searching his notes and repositories", then "Writing the answer" |
| A limit, or a busy model | A yellow notice with the reason, a countdown, and "Try again" once it is over |
| An error, offline, or 35 seconds without a byte | What happened, "Retry", and links to my GitHub and LinkedIn |
| The answer was cut off | The text so far, with "Retry" |
| The visitor stopped it | The text so far, with "Ask again" |
| The answer hit the length limit | The text and a short note |
| The server is starting | A line above the box, which stays usable |

## The side panel

It has what Diablo can do, the examples, links to my projects, and the phone number when `/v1/status` has one. On a narrow screen the "Guide" button under the box opens it. All fixed links are in `src/lib/links.ts`.

## The job match page

- **The box** takes up to 8,000 characters. A longer text stays in it, with a line that says by how much it is too long. A button fills in an example.
- **While it runs** the page lists the three steps, with a button to cancel.
- **The result** has one row per point: the verdict, the reason and up to three sources. What files cannot show stands apart, with a link to book a call. "Copy result" gives plain text with the links.
- The text and the last result are kept for the tab, like the chat.

## The metrics page

Each section starts with one sentence made from the data, and the rest of its numbers open below it. Every number comes from the API, and a missing one shows as a dash or "not measured yet". The two charts, answers per day and seconds per answer, are plain HTML and CSS in one component (`ColumnChart`), with a table under each.

## Loading and polling

The job match page, the metrics page, the trace drawer and the markdown parser are files of their own that load when they are needed, so the first screen does not wait for them.

A deploy removes the files of the old build. A tab that was open before it cannot load them any more, so it shows a short notice with "Reload" in their place, and the chat stays. The job match page and the metrics page first try one reload by themselves (`src/lib/lazyPart.ts`).

| Request | How often |
|---|---|
| `/v1/status` and `/v1/index/status`, on `/status` | every 60 s |
| `/v1/live`, on `/status` | every 5 minutes |
| `/ready` | every 60 s, and every 5 s while the server is starting or unreachable |

The requests of the metrics page run only while the tab is visible (`src/lib/polling.ts`).

## Layout

`src/api/` is the only code that calls `fetch`. `src/lib/` has the logic without React (reading the stream, the messages, what is kept in the tab), and `src/hooks/` connects both to React. The three pages are in `src/pages/`, and `src/components/` has one folder for each part of a page.

## Accessibility

- **Keys.** Enter sends, Shift+Enter adds a line, Escape stops an answer. Keyboard focus is a 2px outline everywhere.
- **The trace drawer and the guide** take the focus, Escape closes them, and the focus goes back to the button that opened them.
- **Screen readers** hear the stage and then "Answer ready" or the error, not every word as it streams.
- **Phones.** Inputs are 16px so that phones do not zoom in, and the box stays above the keyboard.
