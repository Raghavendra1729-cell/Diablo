import type { TraceChunk } from '@/api/types'
import { plural } from '@/lib/format'
import { commitLabel, GROUP_LABEL, repoName, sourceGroup, splitPath } from '@/lib/sources'

function Passage({ chunk: c }: { chunk: TraceChunk }) {
  const { dir, name } = splitPath(c.path)
  const commit = commitLabel(c.sha)
  const facts = [
    c.kind && GROUP_LABEL[sourceGroup(c)],
    c.path && c.end_line > 0 ? `lines ${c.start_line}-${c.end_line}` : null,
    commit && `commit ${commit}`,
  ].filter(Boolean)
  return (
    <li className={`border-l-2 py-1 pl-3 ${c.used === false ? 'border-line' : 'border-accent'}`}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="truncate font-semibold text-ink">{repoName(c.repo)}</span>
        <span className="shrink-0 text-xs text-muted">
          score <span className="font-mono">{c.score.toFixed(2)}</span>
        </span>
      </div>
      {c.path && (
        <p className="flex min-w-0 font-mono text-xs text-muted" title={c.path}>
          <span className="min-w-0 truncate">{dir}</span>
          <span className="shrink-0 text-ink">{name}</span>
        </p>
      )}
      <p className="text-xs text-muted">
        {facts.join(', ')}
        {c.used && facts.length > 0 && ', '}
        {c.used && <span className="font-medium text-accent">listed</span>}
      </p>
    </li>
  )
}

export function Passages({ chunks }: { chunks: TraceChunk[] }) {
  const used = chunks.filter((c) => c.used).length
  // Older traces hold only the listed sources and do not say what else was found.
  const complete = chunks.some((c) => c.used !== undefined)
  return (
    <section>
      <h3 className="mb-1 text-sm font-semibold text-ink">What the model was given</h3>
      {chunks.length === 0 ? (
        <p className="text-muted">Either no search was needed for this answer, or it found nothing.</p>
      ) : (
        <>
          <p className="mb-1 text-muted">
            Hybrid search: one search by meaning and one by exact words, and what ranks high in both comes first.
          </p>
          <p className="mb-3 text-xs text-muted">
            {complete && `The model read ${plural(chunks.length, 'passage')}; ${used} ${used === 1 ? 'is' : 'are'} listed under the answer. `}
            The score only ranks passages within one search and does not say how sure the answer is. Some code files come from a second search, by words
            alone, and their scores have another scale.
          </p>
          <ol className="space-y-2">
            {chunks.map((c) => (
              <Passage key={`${c.rank}-${c.path}-${c.start_line}`} chunk={c} />
            ))}
          </ol>
        </>
      )}
    </section>
  )
}
