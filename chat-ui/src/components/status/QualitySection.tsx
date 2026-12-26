import type { ServiceStatus } from '@/api/types'
import { ExternalLink } from '@/components/ExternalLink'
import { fmtDay, fmtPercent, NOT_MEASURED } from '@/lib/format'
import { LINKS } from '@/lib/links'
import { Meter } from './Meter'
import { Metric } from './Metric'
import { More, Rows, Section } from './Section'

// The API sends the rate and the sample size; together they give back the exact count.
const outOf = (rate: number, n: number) => `${Math.round(rate * n)} of ${n}`

export function QualitySection({ status }: { status: ServiceStatus }) {
  const e = status.eval
  const t = status.tool_eval
  return (
    <Section
      title="Search quality"
      lead={e ? `For ${outOf(e.holdout_hit_rate, e.holdout_n)} test questions, search finds a right source. Code is harder: ${outOf(e.code_read_hit_rate, e.code_read_n)}.` : 'No test run is stored yet.'}
    >
      <p className="max-w-[60ch] text-sm text-muted">
        These are small test sets that Linga wrote, not live traffic. They test the search and the choice of a live lookup, not how good the written answer is.
      </p>
      <ul className="space-y-5">
        {e && (
          <>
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
          </>
        )}
        {t && (
          <Meter
            label="The right live lookup is chosen"
            share={t.tool_selection_accuracy}
            value={t.tool_selection_accuracy?.toFixed(2) ?? NOT_MEASURED}
            note={`${t.n} questions, ${fmtDay(t.run_at)}. They were written together with the tool router, so this shows it handles these phrasings, not every one.`}
          />
        )}
      </ul>
      <More label="More about these runs">
        <Rows>
          <Metric label="Mean reciprocal rank" how="1 divided by the position of the first right result, averaged over the same questions." value={e ? e.holdout_mrr.toFixed(2) : fmtPercent(null)} empty={!e} mono />
          <Metric label="Live value quoted" how="Tool questions with a live value in the answer, of those that need one." value={fmtPercent(t?.live_fact_rate)} empty={t?.live_fact_rate == null} mono />
          {e && <Metric label="Search test ran on commit" value={e.git_sha.slice(0, 7)} mono />}
          {t && <Metric label="Tool test ran on commit" value={t.git_sha.slice(0, 7)} mono />}
        </Rows>
      </More>
      <p className="text-sm">
        <ExternalLink href={LINKS.testingDoc}>How these are measured</ExternalLink>
      </p>
    </Section>
  )
}
