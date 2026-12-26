import { useId, useState } from 'react'
import { ArrowUpRight } from 'lucide-react'
import type { Source } from '@/api/types'
import { commitLabel, GROUP_LABEL, repoName, sortSources, sourceGroup, splitPath } from '@/lib/sources'
import { safeUrl } from '@/lib/urls'

const VISIBLE = 3

function What({ source }: { source: Source }) {
  const group = sourceGroup(source)
  const repo = repoName(source.repo)
  if (group === 'repo' || !source.path) return <span className="truncate font-semibold text-ink">{repo}</span>
  const { dir, name } = splitPath(source.path)
  return (
    <>
      {group !== 'notes' && <span className="min-w-0 shrink-0 truncate font-semibold text-ink sm:max-w-[45%]">{repo}</span>}
      <span className="flex min-w-0 font-mono text-[0.8125rem] text-muted" title={source.path}>
        {group !== 'notes' && dir && <span className="min-w-0 truncate">{dir}</span>}
        <span className="max-w-full shrink-0 truncate text-ink">{name}</span>
      </span>
    </>
  )
}

function Row({ source, index }: { source: Source; index: number }) {
  const href = safeUrl(source.url)
  const group = sourceGroup(source)
  const commit = commitLabel(source.sha)
  const lines = group === 'repo' || source.end_line <= 0 ? null : source.start_line === source.end_line ? `line ${source.start_line}` : `lines ${source.start_line}-${source.end_line}`
  const cls =
    'group flex items-start gap-3 px-3 py-2.5 animate-receipt-in'
  const content = (
    <>
      <span className="mt-px w-4 shrink-0 text-right font-mono text-xs leading-5 tabular-nums text-muted group-hover:text-accent" aria-hidden="true">
        {index + 1}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="flex min-w-0 flex-col text-sm sm:flex-row sm:items-baseline sm:gap-2">
          <What source={source} />
        </span>
        <span className="text-xs text-muted">
          {GROUP_LABEL[group]}
          {lines && `, ${lines}`}
          {commit && (
            <>
              , commit <span className="font-mono">{commit}</span>
            </>
          )}
        </span>
      </span>
      {href && (
        <>
          <ArrowUpRight className="mt-0.5 size-4 shrink-0 text-muted group-hover:text-accent" aria-hidden="true" />
          <span className="sr-only">, opens in a new tab</span>
        </>
      )}
    </>
  )
  const style = { animationDelay: `${Math.min(index, 4) * 40}ms` }
  return (
    <li>
      {href ? (
        <a href={href} target="_blank" rel="noopener noreferrer" style={style} className={`${cls} transition-colors hover:bg-accent-wash focus-visible:bg-accent-wash focus-visible:-outline-offset-2`}>
          {content}
        </a>
      ) : (
        <div style={style} className={cls}>
          {content}
        </div>
      )}
    </li>
  )
}

export function SourceList({ sources }: { sources?: Source[] }) {
  const [expanded, setExpanded] = useState(false)
  const headingId = useId()
  if (!sources || sources.length === 0) return null
  const sorted = sortSources(sources)
  const shown = expanded ? sorted : sorted.slice(0, VISIBLE)
  const hidden = sorted.length - shown.length
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-2">
      <h2 id={headingId} className="flex items-baseline gap-2 text-sm">
        <span className="font-semibold text-ink">Sources</span>
        <span className="text-xs tabular-nums text-muted">{sorted.length} cited, open on GitHub</span>
      </h2>
      <ol className="divide-y divide-line overflow-hidden rounded-box border border-line bg-surface">
        {shown.map((s, i) => (
          <Row key={`${s.url}-${i}`} source={s} index={i} />
        ))}
      </ol>
      {hidden > 0 && (
        <button type="button" onClick={() => setExpanded(true)} className="w-fit cursor-pointer rounded-control py-1 text-sm font-medium text-accent underline-offset-4 hover:underline">
          Show {hidden} more
        </button>
      )}
    </section>
  )
}
