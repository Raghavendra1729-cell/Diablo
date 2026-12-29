import type { ServiceStatus } from '@/api/types'
import { DASH, fmtDay, fmtDuration, fmtSeconds, plural } from '@/lib/format'

function Figure({ value, label, note }: { value: string; label: string; note: string }) {
  return (
    <div className="flex flex-col border-t-2 border-ink pt-3">
      <dt className="order-2 mt-1 text-sm font-semibold text-ink">{label}</dt>
      <dd className="order-1 font-mono text-[2rem] leading-none font-medium tracking-[-0.05em] [word-spacing:-0.3em] text-ink sm:text-[2.5rem]">{value}</dd>
      <dd className="order-3 mt-0.5 min-h-8 text-xs text-muted">{note}</dd>
    </div>
  )
}

// The four numbers for a reader with half a minute. It keeps its place while the status loads.
export function Headline({ status }: { status: ServiceStatus | null }) {
  const first = status?.latency_ms.first_token.p50 ?? null
  const answers = status?.usage?.answers_total ?? null
  const kept = status?.history?.kept_days
  const push = status?.index.push_to_searchable_s
  const test = status?.answer_eval
  return (
    <dl className="mt-8 grid grid-cols-2 gap-x-5 gap-y-7 lg:grid-cols-4">
      <Figure
        value={test ? `${test.right} of ${test.n}` : DASH}
        label="test questions passed"
        note={!status ? '' : test ? `the project's own questions, on the live site, ${fmtDay(test.run_at)}` : 'not measured yet'}
      />
      <Figure
        value={first === null ? DASH : fmtDuration(first)}
        label="to the first word"
        note={!status ? '' : first === null ? 'no answers in the last 24 h' : `median, ${plural(status.latency_ms.n, 'answer')} in 24 h`}
      />
      <Figure
        value={push?.p50 == null ? DASH : fmtSeconds(push.p50)}
        label="from push to searchable"
        note={!push ? '' : push.p50 === null ? 'no pushes measured yet' : `median, ${plural(push.n, 'push', 'pushes')}`}
      />
      <Figure
        value={answers === null ? DASH : String(answers)}
        label="answers given"
        note={!status ? '' : `${kept ? `last ${kept} days` : 'in the request log'}, test questions included`}
      />
    </dl>
  )
}
