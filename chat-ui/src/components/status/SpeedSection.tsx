import type { ServiceStatus } from '@/api/types'
import { fmtDuration, NOT_MEASURED, plural } from '@/lib/format'
import { ColumnChart, type Column } from './ColumnChart'
import { Metric } from './Metric'
import { More, Rows, Section } from './Section'

// "0 to 1 s", "1 to 2 s" and so on, and "10 s or more" for the last group.
export function secondColumns(counts: number[]): Column[] {
  const last = counts.length - 1
  return counts.map((value, s) => ({ label: s === last ? `${s} s or more` : `${s} to ${s + 1} s`, tick: s === last ? `${s}+` : String(s), value }))
}

const duration = (ms: number | null) => (ms === null ? NOT_MEASURED : fmtDuration(ms))

export function SpeedSection({ status }: { status: ServiceStatus }) {
  const { first_token: first, total, n } = status.latency_ms
  const counts = status.history?.answers_by_second
  const lead =
    first.p50 !== null && total.p50 !== null
      ? `Half of the answers start within ${fmtDuration(first.p50)}, and half are finished within ${fmtDuration(total.p50)}.`
      : 'No answers in the last 24 hours, so there is no median to show.'
  return (
    <Section title="Speed" lead={lead}>
      {counts && (
        <ColumnChart
          title={`Seconds until an answer was finished, last ${status.history?.kept_days} days`}
          heading="Time to finish"
          columns={secondColumns(counts)}
          ticksAtEdge
        />
      )}
      <More label="All numbers for the last 24 hours">
        <Rows>
          <Metric label="First word, half of the answers" how="Median time from the request to the first word. Web chat only." value={duration(first.p50)} empty={first.p50 === null} mono />
          <Metric label="First word, 95 of 100 answers" how="95th percentile of the same time." value={duration(first.p95)} empty={first.p95 === null} mono />
          <Metric label="Finished, half of the answers" how="Median time to the end of the answer. Refusals count too, and those need no model." value={duration(total.p50)} empty={total.p50 === null} mono />
          <Metric label="Finished, 95 of 100 answers" how="95th percentile of the same time." value={duration(total.p95)} empty={total.p95 === null} mono />
          <Metric label="Measured on" how="All times are taken on the server, so your network comes on top." value={plural(n, 'answer')} mono />
        </Rows>
      </More>
    </Section>
  )
}
