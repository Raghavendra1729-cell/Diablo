import type { ServiceStatus } from '@/api/types'
import { ExternalLink } from '@/components/ExternalLink'
import { fmtDay } from '@/lib/format'
import { LINKS } from '@/lib/links'
import { Meter } from './Meter'
import { Metric } from './Metric'
import { More, Rows, Section } from './Section'

// The API sends the rate and the sample size; together they give back the exact count.
const outOf = (rate: number, n: number) => `${Math.round(rate * n)} of ${n}`

export function SearchSection({ status }: { status: ServiceStatus }) {
  const e = status.eval
  if (!e) return <Section title="Search quality" lead="No test run is stored yet." />
  return (
    <Section
      title="Search quality"
      lead={`For ${outOf(e.holdout_hit_rate, e.holdout_n)} test questions, search finds a right source. Code is harder: ${outOf(e.code_read_hit_rate, e.code_read_n)}.`}
    >
      <p className="max-w-[60ch] text-sm text-muted">
        These are small test sets made for this project, not live traffic. They test the search alone, before a model writes the answer.
      </p>
      <ul className="space-y-5">
        <Meter
          label="A right source is found"
          share={e.holdout_hit_rate}
          value={e.holdout_hit_rate.toFixed(2)}
          note={`An expected file was in the top ${e.k} results. ${e.holdout_n} questions, never used for tuning, ${fmtDay(e.run_at)}.`}
        />
        <Meter
          label="The fact in the code is read"
          share={e.code_read_hit_rate}
          value={e.code_read_hit_rate.toFixed(2)}
          note={`Search and the file read put the expected fact in front of the model. ${e.code_read_n} questions about code, ${fmtDay(e.run_at)}.`}
        />
      </ul>
      <More label="More about this run">
        <Rows>
          <Metric label="Mean reciprocal rank" how="1 divided by the position of the first right result, averaged over the same questions." value={e.holdout_mrr.toFixed(2)} mono />
          <Metric label="Ran on commit" value={e.git_sha.slice(0, 7)} mono />
        </Rows>
      </More>
      <p className="text-sm">
        <ExternalLink href={LINKS.testingDoc}>How this is measured</ExternalLink>
      </p>
    </Section>
  )
}
