import { ArrowUpRight } from 'lucide-react'
import type { ServiceStatus } from '@/api/types'
import { Example } from '@/components/Example'
import { fmtDay, fmtDuration } from '@/lib/format'
import type { Suggestion } from '@/lib/suggestions'

interface Props {
  // Starter questions. Empty when the side panel, which shows them too, is on screen.
  suggestions: Suggestion[]
  onAsk: (text: string) => void
  status: ServiceStatus | null
}

interface Fact {
  value: string
  text: string
}

// Three measured numbers. One that is not known right now is left out.
function factsOf(status: ServiceStatus): Fact[] {
  const { answer_eval: test, index, latency_ms: latency } = status
  const facts: Fact[] = []
  if (index.repos) facts.push({ value: String(index.repos), text: 'repositories indexed' })
  if (test) facts.push({ value: `${test.right} of ${test.n}`, text: `test questions passed, ${fmtDay(test.run_at)}` })
  if (latency.first_token.p50 !== null) facts.push({ value: fmtDuration(latency.first_token.p50), text: 'to the first word (median)' })
  return facts
}

// It holds the place of the real numbers while they load, so nothing on the page moves when they arrive.
const LOADING: Fact[] = [
  { value: '00', text: 'repositories indexed' },
  { value: '00 of 00', text: 'test questions passed, 00 Dec 2026' },
  { value: '0.0 s', text: 'to the first word (median)' },
]

export function EmptyState({ suggestions, onAsk, status }: Props) {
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
      {suggestions.length > 0 && (
        <ul aria-label="Questions to start with" className="flex animate-rise flex-col gap-2 [animation-delay:160ms]">
          {suggestions.slice(0, 3).map((s) => (
            <li key={s.text}>
              <Example
                example={s}
                onAsk={onAsk}
                className="group flex min-h-12 w-full cursor-pointer items-center justify-between gap-3 rounded-box border border-line bg-surface px-4 py-2.5 text-left text-[0.9375rem] font-medium text-ink transition-colors hover:border-accent active:bg-accent-wash"
              >
                {s.text}
                <ArrowUpRight className="size-4 shrink-0 text-muted group-hover:text-accent" aria-hidden="true" />
              </Example>
            </li>
          ))}
        </ul>
      )}
      <ul aria-label="Measured on this site" className={`flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted ${status ? '' : 'invisible'}`}>
        {(status ? factsOf(status) : LOADING).map(({ value, text }) => (
          <li key={text}>
            <span className="font-semibold tabular-nums text-ink">{value}</span> {text}
          </li>
        ))}
      </ul>
    </div>
  )
}
