import { useId, useState } from 'react'
import type { Source } from '@/api/types'
import { SourceRows } from '@/components/SourceRows'
import { sortSources } from '@/lib/sources'

const VISIBLE = 3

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
        <span className="text-xs tabular-nums text-muted">{sorted.length} listed, open on GitHub</span>
      </h2>
      <SourceRows sources={shown} />
      {hidden > 0 && (
        <button type="button" onClick={() => setExpanded(true)} className="w-fit cursor-pointer rounded-control py-1 text-sm font-medium text-accent underline-offset-4 hover:underline">
          Show {hidden} more
        </button>
      )}
    </section>
  )
}
