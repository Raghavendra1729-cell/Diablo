import { useEffect, useState } from 'react'
import { getTrace } from '@/api/trace'
import { ApiError } from '@/api/client'
import type { Trace } from '@/api/types'
import { Sheet } from '@/components/Sheet'
import { repoName } from '@/lib/sources'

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
      {state.kind === 'loading' && <p className="text-sm text-muted">Loading the trace</p>}
      {state.kind === 'missing' && <p className="text-sm text-ink">No trace was found for this answer.</p>}
      {state.kind === 'failed' && <p className="text-sm text-danger">The trace could not be loaded.</p>}
      {state.kind === 'ready' && <TraceBody trace={state.trace} />}
    </Sheet>
  )
}

function TraceBody({ trace }: { trace: Trace }) {
  const max = Math.max(1, ...trace.stages.map((s) => s.ms))
  return (
    <div className="space-y-8 text-sm">
      <section>
        <h3 className="mb-3 text-sm font-semibold text-ink">Stages</h3>
        {trace.stages.length === 0 ? (
          <p className="text-muted">No stages were recorded.</p>
        ) : (
          <ul className="space-y-3">
            {trace.stages.map((s) => (
              <li key={s.name}>
                <div className="mb-1 flex justify-between text-xs text-muted">
                  <span>{s.name}</span>
                  <span className="tabular-nums">{s.ms} ms</span>
                </div>
                <div className="h-1.5 rounded-full bg-sunken">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${(s.ms / max) * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h3 className="mb-3 text-sm font-semibold text-ink">Passages used</h3>
        {trace.chunks.length === 0 ? (
          <p className="text-muted">No passages were retrieved.</p>
        ) : (
          <ol className="space-y-2">
            {trace.chunks.map((c) => (
              <li key={`${c.rank}-${c.path}-${c.start_line}`} className="border-l-2 border-accent px-3 py-1">
                <div className="flex justify-between gap-3">
                  <span className="truncate font-semibold text-ink">{repoName(c.repo)}</span>
                  <span className="tabular-nums text-muted">{c.score.toFixed(2)}</span>
                </div>
                <p className="break-all font-mono text-xs text-muted">{c.path}</p>
                <p className="text-xs tabular-nums text-muted">
                  lines {c.start_line}-{c.end_line}, <span className="font-mono">{c.sha.slice(0, 7)}</span>
                </p>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section>
        <h3 className="mb-3 text-sm font-semibold text-ink">Model</h3>
        <p className="text-muted">Provider: {trace.provider ?? 'unknown'}</p>
        <p className="text-muted">Fallback used: {trace.fallback ? 'yes' : 'no'}</p>
      </section>
    </div>
  )
}
