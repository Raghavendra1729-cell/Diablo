import { Check, Copy } from 'lucide-react'
import { Link } from 'react-router'
import { ExternalLink } from '@/components/ExternalLink'
import { SourceRows } from '@/components/SourceRows'
import { useCopy } from '@/hooks/useCopy'
import { plural } from '@/lib/format'
import {
  headline,
  matchAsText,
  notChecked,
  ONLY_HE_KNOWS,
  theRest,
  VERDICT_TEXT,
  WRITTEN_BY_A_MODEL,
  type MatchPoint,
  type MatchResult,
  type Verdict,
} from '@/lib/jobMatch'
import { LINKS } from '@/lib/links'
import { BOOK_A_CALL } from '@/lib/suggestions'

const LOOK: Record<Verdict, { text: string; dot: string }> = {
  backed: { text: 'text-ok', dot: 'bg-ok' },
  partly: { text: 'text-warn', dot: 'border-2 border-warn' },
  none: { text: 'text-muted', dot: 'border border-edge' },
}

function Point({ point }: { point: MatchPoint }) {
  const { text, dot } = LOOK[point.verdict]
  return (
    <li className="grid gap-x-6 gap-y-1.5 border-t border-line py-5 sm:grid-cols-[10rem_minmax(0,1fr)]">
      <p className={`flex items-center gap-2 text-sm font-medium sm:h-6 ${text}`}>
        <span className={`size-2 shrink-0 rounded-full ${dot}`} aria-hidden="true" />
        {VERDICT_TEXT[point.verdict]}
      </p>
      <div className="min-w-0 break-words">
        <h3 className="text-base font-semibold text-ink">{point.point}</h3>
        <p className="mt-0.5 text-sm text-muted">{point.reason}</p>
        {point.sources.length > 0 && (
          <div className="mt-3">
            <SourceRows sources={point.sources} />
          </div>
        )}
      </div>
    </li>
  )
}

function Ask({ items, booking }: { items: string[]; booking: boolean }) {
  return (
    <section aria-labelledby="ask-him" className="mt-4 rounded-box bg-sunken px-4 py-4">
      <h2 id="ask-him" className="text-base font-semibold text-ink">
        Ask him
      </h2>
      <p className="mt-0.5 text-sm text-muted">{ONLY_HE_KNOWS}</p>
      {items.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm break-words text-ink marker:text-muted">
          {items.map((item, i) => (
            <li key={`${i}-${item}`}>{item}</li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-sm">
        {booking ? (
          <Link to="/" state={{ ask: BOOK_A_CALL }} className="rounded-control font-medium text-accent underline underline-offset-2">
            Book a call with him
          </Link>
        ) : (
          <ExternalLink href={LINKS.linkedin}>Write to him on LinkedIn</ExternalLink>
        )}
      </p>
    </section>
  )
}

export function MatchReport({ result, booking }: { result: MatchResult; booking: boolean }) {
  const { copied, copy } = useCopy()
  const CopyIcon = copied ? Check : Copy
  if (result.message) return <p className="max-w-[60ch] rounded-box bg-sunken px-4 py-3.5 text-sm text-ink">{result.message}</p>

  const rest = theRest(result.points)
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h2 className="text-xl font-bold tracking-[-0.03em] text-pretty text-ink">{headline(result.points)}</h2>
          <p className="mt-1 text-sm text-muted">
            {rest && `${rest}. `}
            {result.searched_repos !== null && `Searched ${plural(result.searched_repos, 'repository', 'repositories')} and his notes.`}
          </p>
        </div>
        <button
          type="button"
          onClick={() => copy(matchAsText(result, `${window.location.origin}/match`))}
          className={`inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-control border border-line px-3 text-sm font-medium transition-colors hover:border-accent ${copied ? 'text-ok' : 'text-ink'}`}
        >
          <CopyIcon className="size-3.5" aria-hidden="true" />
          {copied ? 'Copied' : 'Copy result'}
        </button>
      </div>
      {result.not_checked.length > 0 && <p className="mt-3 max-w-[72ch] text-sm break-words text-ink">{notChecked(result.not_checked)}</p>}
      <p className="mt-3 mb-5 max-w-[72ch] text-sm text-muted">{WRITTEN_BY_A_MODEL}</p>
      <ul aria-label="Points of the job description">
        {result.points.map((point, i) => (
          <Point key={`${i}-${point.point}`} point={point} />
        ))}
      </ul>
      <Ask items={result.ask} booking={booking} />
    </>
  )
}
