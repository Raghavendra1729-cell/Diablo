import { ArrowUpRight } from 'lucide-react'
import type { Suggestion } from '@/lib/suggestions'

interface Props {
  // Starter questions. The page passes them only when the side panel is not on screen.
  suggestions?: Suggestion[]
  onAsk?: (text: string) => void
  // How many repositories are indexed right now, from /v1/status.
  repos?: number | null
}

export function EmptyState({ suggestions = [], onAsk, repos }: Props) {
  const starters = onAsk ? suggestions.slice(0, 3) : []
  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-1 flex-col justify-center-safe gap-5 py-2 sm:py-12">
      <h2 className="animate-rise text-display font-bold tracking-[-0.04em] text-balance text-ink">
        Ask me anything about Linga's work.
        <span className="block text-muted">With sources you can open.</span>
      </h2>
      <p className="max-w-[58ch] animate-rise text-base text-muted [animation-delay:70ms]">
        Diablo answers from his resume, his own notes and his GitHub repositories, and checks his coding profiles and
        latest pushes live. When they do not cover a question, it says so.
      </p>
      {starters.length > 0 && (
        <ul aria-label="Questions to start with" className="flex animate-rise flex-col gap-2 [animation-delay:160ms]">
          {starters.map((s) => (
            <li key={s.text}>
              <button
                type="button"
                onClick={() => onAsk?.(s.text)}
                className="group flex min-h-12 w-full cursor-pointer items-center justify-between gap-3 rounded-box border border-line bg-surface px-4 py-2.5 text-left text-[0.9375rem] font-medium text-ink transition-colors hover:border-accent active:bg-accent-wash"
              >
                {s.text}
                <ArrowUpRight className="size-4 shrink-0 text-muted group-hover:text-accent" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {/* The line keeps its height while the status loads, so the questions above it do not move. */}
      <p className="flex min-h-5 items-center gap-2 text-sm text-muted">
        {repos != null && repos > 0 && (
          <>
            <span className="size-1.5 shrink-0 rounded-full bg-ok" aria-hidden="true" />
            <span>
              <span className="font-semibold tabular-nums text-ink">{repos}</span> repositories indexed, cited by file,
              line and commit
            </span>
          </>
        )}
      </p>
    </div>
  )
}
