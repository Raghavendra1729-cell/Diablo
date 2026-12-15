# Diablo chat UI

React 19, Vite, Tailwind v4 and TypeScript. Two routes: `/` (chat) and `/status`.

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

The idea is "answers with receipts". The answer is the thing a recruiter came for, so it is set as plain serif prose (Source Serif 4) with no bubble around it. The question sits in a small box on the right. Under each answer there is a short list of the files it came from: repo, path, line range and the commit, each row linking to GitHub at that commit. That list is the one part of the page I let stand out, with a thin blue edge on the left of each row. Everything else is quiet: Geist for the interface, Geist Mono for paths and hashes, one ink blue accent (#2B4ACB), 1px borders and two radii (6px for controls, 12px for boxes).

All colours, font sizes and radii are tokens in `src/index.css`. Components use the token names (`bg-surface`, `text-muted`, `rounded-box`), never hex values. The same tokens have a dark set that switches with the system setting; there is no toggle.

Motion is kept to three places: the caret while an answer streams, the source rows fading in when they arrive, and the side sheets sliding in. All three turn off with reduced motion.

States I designed for: waiting for the first word ("Searching Linga's repositories", then "Writing"), rate limited (a yellow notice with the real reason, like the model budget being used up), an answer that ran too long, an error with Retry, an answer cut off or stopped, and the server waking up from a cold start (a line above the composer, and the composer stays usable). An answer that hits the length limit keeps its text and gets a short note; the backend marks it with `truncated` on the done event.

If the status payload has `features.voice_number`, the empty chat and the "What I know" panel show "Prefer to talk? Call ..." as a phone link. Without it they show nothing.

## Layout

- `src/api/` the only code that calls `fetch`: client, chat (SSE stream), trace, calendar, status
- `src/lib/` pure functions: SSE parser, the chat message model and stream event handling (`chatMessage.ts`), history, response and source validation, source sorting, URLs, formatting
- `src/hooks/` chat stream, readiness and status polling, index status, calendar, copy
- `src/components/` chat (messages, source list, composer), the side sheet, trace drawer, knowledge panel, booking form, status sections
- `src/pages/` ChatPage and StatusPage

## Accessibility

Keyboard focus is a 2px accent outline everywhere. The trace drawer and the mobile "What I know" panel are dialogs: focus moves in, Tab stays inside, Escape closes, and focus goes back to the button that opened them. Screen readers get one polite live region that says the stage and then "Answer ready" (or the error), instead of the whole token stream. Inputs are 16px so phones do not zoom in on focus.
