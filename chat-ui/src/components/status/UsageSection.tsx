import type { ServiceStatus } from '@/api/types'
import { count, fmtDay, plural } from '@/lib/format'
import { LIMITS_NOTE } from '@/lib/limits'
import { ColumnChart, type Column } from './ColumnChart'
import { Metric } from './Metric'
import { More, Rows, Section } from './Section'

// Every third day gets a tick, counted back from today, so the labels fit on a phone.
export function dayColumns(days: { day: string; answers: number }[]): Column[] {
  return days.map(({ day, answers }, i) => ({
    label: fmtDay(day),
    tick: (days.length - 1 - i) % 3 === 0 ? String(Number(day.slice(8))) : undefined,
    value: answers,
  }))
}

export function UsageSection({ status }: { status: ServiceStatus }) {
  const u = status.usage
  const days = status.history?.answers_by_day
  const refused = status.providers.errors_24h?.rate_limited
  const week = u?.answers_7d
  const kept = status.history?.kept_days
  return (
    <Section title="Usage and limits" lead={week == null ? 'The answers could not be counted right now.' : `${plural(week, 'answer')} in the last 7 days.`}>
      <p className="max-w-[60ch] text-sm text-muted">These are answers, not visitors, and the project's own test questions are among them.</p>
      {days && <ColumnChart title={`Answers a day, last ${days.length} days (UTC)`} heading="Day" columns={dayColumns(days)} />}
      <p className="max-w-[60ch] text-sm text-muted">
        <span className="font-semibold text-ink">Limits. </span>
        {LIMITS_NOTE} If you reach one, the chat keeps your question and counts down to when you can send it again.
      </p>
      <More label="All counts">
        <Rows>
          <Metric label="Answers, last 24 h" value={count(u?.answers_24h)} empty={u?.answers_24h == null} mono />
          <Metric label="Answers, last 7 days" value={count(week)} empty={week == null} mono />
          <Metric label={kept ? `Answers, last ${kept} days` : 'Answers in the request log'} how="Older rows are deleted, so this is the longest period there is." value={count(u?.answers_total)} empty={u?.answers_total == null} mono />
          <Metric label="Questions stopped by a limit, last 24 h" how="The gateway said no because of the visitor limit, the shared limit or the daily budget." value={count(refused)} empty={refused == null} mono />
        </Rows>
      </More>
    </Section>
  )
}
