import type { Trace } from '@/api/types'
import { fmtDuration } from '@/lib/format'
import { toolLabel } from '@/lib/tools'

export function ToolCalls({ tools }: { tools: Trace['tools'] }) {
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold text-ink">Live lookups</h3>
      <ul className="divide-y divide-line border-y border-line">
        {tools.map((t, i) => (
          <li key={`${i}-${t.name}`} className="flex justify-between gap-3 py-2">
            <span className="text-ink">{toolLabel(t.name)}</span>
            <span className="shrink-0 font-mono text-xs leading-5 text-muted">
              {!t.ok && <span className="text-danger">failed, </span>}
              {fmtDuration(t.ms)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
