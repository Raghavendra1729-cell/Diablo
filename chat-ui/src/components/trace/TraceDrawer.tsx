import { useEffect, useState } from 'react'
import { getTrace } from '@/api/trace'
import { ApiError } from '@/api/client'
import type { Trace } from '@/api/types'
import { Sheet } from '@/components/Sheet'
import { Passages } from './Passages'
import { Steps } from './Steps'
import { ToolCalls } from './ToolCalls'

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
      {state.kind === 'missing' && <p className="text-sm text-ink">No details are stored for this answer.</p>}
      {state.kind === 'failed' && <p className="text-sm text-danger">The details could not be loaded. Close this and try again.</p>}
      {state.kind === 'ready' && <TraceBody trace={state.trace} />}
    </Sheet>
  )
}

function TraceBody({ trace }: { trace: Trace }) {
  return (
    <div className="space-y-8 text-sm">
      <p className="text-muted">What happened for this one answer, measured on the server. Diablo keeps the timings and sources, not the words of the chat.</p>
      <Steps stages={trace.stages} parts={trace.parts} totalMs={trace.total_ms ?? null} />
      <Passages chunks={trace.chunks} />
      {trace.tools.length > 0 && <ToolCalls tools={trace.tools} />}
      <section>
        <h3 className="mb-2 text-sm font-semibold text-ink">Model</h3>
        <p className="text-muted">
          {trace.provider === 'direct'
            ? 'Answered by the direct provider, because the gateway was down.'
            : trace.provider === 'gateway'
              ? 'Answered through the model gateway.'
              : 'No model provider was recorded for this answer.'}
          {trace.fallback && trace.provider !== 'direct' && ' A fallback was used.'}
        </p>
      </section>
    </div>
  )
}
