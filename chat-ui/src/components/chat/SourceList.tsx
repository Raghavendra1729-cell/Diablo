import { useId, useState } from 'react'
import type { Source } from '@/api/types'
import { repoName, sortSources } from '@/lib/sources'
import { safeUrl } from '@/lib/urls'

const VISIBLE = 3

function Row({ source, index }: { source: Source; index: number }) {
  const href = safeUrl(source.url)
  const cls =
    'group grid min-h-9 grid-cols-[1fr_auto] items-center gap-x-3 border-l-2 border-accent px-2.5 py-1.5 rounded-r-control animate-receipt-in sm:grid-cols-[9rem_1fr_auto_auto]'
  const content = (
    <>
      <span className="truncate text-sm font-semibold text-ink max-sm:col-start-1 max-sm:row-start-1">{repoName(source.repo)}</span>
      <span className="overflow-hidden text-ellipsis whitespace-nowrap text-left font-mono text-sm text-muted [direction:rtl] group-hover:text-ink group-focus-visible:text-ink max-sm:col-start-1 max-sm:row-start-2">
        <bdi>{source.kind === 'repo_card' ? repoName(source.repo) : source.path}</bdi>
      </span>
      <span className="text-sm tabular-nums text-ink max-sm:col-start-2 max-sm:row-start-1">
        {source.kind !== 'repo_card' && `lines ${source.start_line}-${source.end_line}`}
      </span>
      <span className="font-mono text-xs text-muted max-sm:col-start-2 max-sm:row-start-2">{source.sha.slice(0, 7)}</span>
      {href && <span className="sr-only">, opens in a new tab</span>}
    </>
  )
  const style = { animationDelay: `${Math.min(index, 4) * 40}ms` }
  return (
    <li>
      {href ? (
        <a href={href} target="_blank" rel="noopener noreferrer" style={style} className={`${cls} hover:bg-accent-wash focus-visible:bg-accent-wash`}>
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

interface Props {
  sources?: Source[]
  searched?: boolean
}

export function SourceList({ sources, searched }: Props) {
  const [expanded, setExpanded] = useState(false)
  const headingId = useId()
  if (!sources) return null
  if (sources.length === 0) {
    return searched ? <p className="text-xs text-muted">No source files were used for this answer.</p> : null
  }
  const sorted = sortSources(sources)
  const shown = expanded ? sorted : sorted.slice(0, VISIBLE)
  const hidden = sorted.length - shown.length
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-2">
      <h2 id={headingId} className="text-sm font-semibold text-ink">
        Sources
      </h2>
      <ol className="flex flex-col">
        {shown.map((s, i) => (
          <Row key={`${s.url}-${i}`} source={s} index={i} />
        ))}
      </ol>
      {hidden > 0 && (
        <button type="button" onClick={() => setExpanded(true)} className="w-fit cursor-pointer rounded-control text-sm text-accent hover:underline">
          Show {hidden} more
        </button>
      )}
    </section>
  )
}
