import { useEffect, useState } from 'react'
import { getTrace } from '@/api/trace'
import { ApiError } from '@/api/client'
import type { Trace } from '@/api/types'
import { Sheet } from '@/components/Sheet'
import { fmtDuration } from '@/lib/format'
import { commitLabel, repoName, splitPath } from '@/lib/sources'

type State = { kind: 'loading' } | { kind: 'missing' } | { kind: 'failed' } | { kind: 'ready'; trace: Trace }

export function TraceDrawer({ requestId, onClose }: { requestId: string; onClose: () => void }) {
  const [state, setState] = useState<State>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    getTrace(requestId, controller.signal)
      .then((trace) => setState({ kind: 'ready', trace }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return
        setState({ kind: err instanceof ApiError && err.status === 404 ? 'missing' : 'failed' })
      })
    return () => controller.abort()
  }, [requestId])

  return (
    <Sheet title="How this was answered" onClose={onClose}>
      {state.kind === 'loading' && <p className="text-sm text-muted">Loading</p>}
      {state.kind === 'missing' && <p className="text-sm text-ink">No trace was found for this answer.</p>}
      {state.kind === 'failed' && <p className="text-sm text-danger">The trace could not be loaded.</p>}
      {state.kind === 'ready' && <TraceBody trace={state.trace} />}
    </Sheet>
  )
}

const STAGE_NAMES: Record<string, string> = {
  guardrails: 'Safety checks',
  retrieve: 'Search',
  read_file: 'Reading a file',
  model: 'Writing the answer',
}

const stageName = (name: string) => STAGE_NAMES[name] ?? name.replace(/_/g, ' ')

function TraceBody({ trace }: { trace: Trace }) {
  const max = Math.max(1, ...trace.stages.map((s) => s.ms))
  const total = trace.stages.reduce((sum, s) => sum + s.ms, 0)
  return (
    <div className="space-y-8 text-sm">
      <p className="text-muted">The steps behind this one answer. Diablo keeps the timings and sources, not the words of the chat.</p>
      <section>
        <h3 className="mb-3 flex justify-between text-sm font-semibold text-ink">
          <span>Steps</span>
          {total > 0 && <span className="font-normal tabular-nums text-muted">{fmtDuration(total)} in all</span>}
        </h3>
        {trace.stages.length === 0 ? (
          <p className="text-muted">No steps were recorded.</p>
        ) : (
          <ol className="space-y-3">
            {trace.stages.map((s, i) => (
              <li key={`${i}-${s.name}`}>
                <div className="mb-1 flex justify-between gap-3 text-xs">
                  <span className="text-ink">{stageName(s.name)}</span>
                  <span className="tabular-nums text-muted">{fmtDuration(s.ms)}</span>
                </div>
                <div className="h-1.5 rounded-full bg-sunken" aria-hidden="true">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(1, (s.ms / max) * 100)}%` }} />
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section>
        <h3 className="mb-1 text-sm font-semibold text-ink">Passages the model was given</h3>
        <p className="mb-3 text-xs text-muted">In the order they were given. The score is how closely each one matched the question.</p>
        {trace.chunks.length === 0 ? (
          <p className="text-muted">No passages were retrieved.</p>
        ) : (
          <ol className="space-y-2">
            {trace.chunks.map((c) => {
              const { dir, name } = splitPath(c.path)
              const commit = commitLabel(c.sha)
              return (
                <li key={`${c.rank}-${c.path}-${c.start_line}`} className="border-l-2 border-accent py-1 pl-3">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="truncate font-semibold text-ink">{repoName(c.repo)}</span>
                    <span className="shrink-0 text-xs tabular-nums text-muted">score {c.score.toFixed(2)}</span>
                  </div>
                  <p className="flex min-w-0 font-mono text-xs text-muted" title={c.path}>
                    <span className="min-w-0 truncate">{dir}</span>
                    <span className="shrink-0 text-ink">{name}</span>
                  </p>
                  <p className="text-xs tabular-nums text-muted">
                    {c.path ? `lines ${c.start_line}-${c.end_line}` : 'Repository summary'}
                    {commit && (
                      <>
                        , commit <span className="font-mono">{commit}</span>
                      </>
                    )}
                  </p>
                </li>
              )
            })}
          </ol>
        )}
      </section>

      <section>
        <h3 className="mb-2 text-sm font-semibold text-ink">Model</h3>
        <p className="text-muted">
          {trace.provider === 'direct'
            ? 'Answered by the direct provider, because the gateway was down.'
            : trace.provider === 'gateway'
              ? 'Answered through the model gateway.'
              : 'The provider was not recorded.'}
          {trace.fallback && trace.provider !== 'direct' && ' A fallback was used.'}
        </p>
      </section>
    </div>
  )
}
