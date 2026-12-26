import type { Trace } from '@/api/types'
import { fmtDuration } from '@/lib/format'

// A step the page has no name for is shown under the name the server gives it.
const STAGE_NAMES: Record<string, string> = {
  guardrails: 'Safety checks',
  retrieve: 'Finding sources',
  search: 'Search by meaning and by words',
  read_code: 'Reading code files',
  tools: 'Live lookups',
  model: 'Model writes the answer',
  model_wait: 'Waiting for the model to start',
  thinking: 'Model thinks before the first word',
}

function stageName(name: string): string {
  const words = STAGE_NAMES[name] ?? name.replace(/_/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

interface Props {
  stages: Trace['stages']
  // Each part lies inside one stage, so it is shown under it and never added to it.
  parts: Trace['parts']
  totalMs: number | null
}

export function Steps({ stages, parts, totalMs }: Props) {
  const longest = Math.max(1, totalMs ?? 0, ...stages.map((s) => s.ms))
  return (
    <section>
      <h3 className="mb-3 flex justify-between text-sm font-semibold text-ink">
        <span>Time per step</span>
        {totalMs !== null && (
          <span className="font-normal text-muted">
            total <span className="font-mono text-ink">{fmtDuration(totalMs)}</span>
          </span>
        )}
      </h3>
      {stages.length === 0 ? (
        <p className="text-muted">No steps were recorded.</p>
      ) : (
        <ol className="space-y-3">
          {stages.map((s, i) => (
            <li key={`${i}-${s.name}`}>
              <div className="mb-1 flex justify-between gap-3 text-xs">
                <span className="text-ink">{stageName(s.name)}</span>
                <span className="font-mono text-muted">{fmtDuration(s.ms)}</span>
              </div>
              <div className="h-1.5 rounded-full bg-sunken" aria-hidden="true">
                {s.ms >= 1 && <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(1, (s.ms / longest) * 100)}%` }} />}
              </div>
              <ul className="mt-1.5 space-y-1 pl-3 text-xs text-muted empty:hidden">
                {parts
                  .filter((p) => p.part_of === s.name)
                  .map((p) => (
                    <li key={p.name} className="flex justify-between gap-3">
                      <span>{stageName(p.name)}</span>
                      <span className="font-mono">{fmtDuration(p.ms)}</span>
                    </li>
                  ))}
              </ul>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
