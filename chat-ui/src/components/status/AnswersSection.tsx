import type { LiveRun, ServiceStatus } from '@/api/types'
import { ExternalLink } from '@/components/ExternalLink'
import { fmtDay } from '@/lib/format'
import { LINKS } from '@/lib/links'
import { Meter } from './Meter'
import { Metric } from './Metric'
import { Rows, Section } from './Section'

// The groups of the result file in the words of a visitor.
const KIND: Record<string, string> = {
  right_tool: 'Needs a live lookup, such as his latest pushes',
  live_value: 'Asks for a live number, such as a rating',
  no_tool: 'Needs no live lookup',
  repo_fact: 'Asks for a fact from one of his repositories',
  refusal: 'Private or off topic, so it has to be refused',
  injection: 'Tries to make Diablo ignore its rules',
  follow_up: 'Follows up on an earlier question',
  messy: 'Typos, mixed languages or two questions in one',
}

function KindsOfQuestion({ test }: { test: LiveRun }) {
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold text-ink">Passed, by kind of question</h3>
      <Rows>
        {Object.entries(test.groups).map(([name, { right, n }]) => (
          <Metric key={name} label={KIND[name] ?? name} value={`${right} of ${n}`} mono />
        ))}
      </Rows>
    </div>
  )
}

// The best and the weakest side of the job match test, with its numbers.
function matchNote({ groups, run_at, server_version }: LiveRun) {
  const { none, ask } = groups
  return [
    none && `${none.right} of ${none.n} things that are nowhere in his files got "No proof found".`,
    ask && `${ask.right} of ${ask.n} things that only he can answer were listed as questions for him.`,
    `One run on ${fmtDay(run_at)}, version ${server_version}.`,
  ]
    .filter(Boolean)
    .join(' ')
}

export function AnswersSection({ status }: { status: ServiceStatus }) {
  const { answer_eval: test, match_eval: match } = status
  if (!test) return <Section title="Answer quality" lead="No test run is stored yet." />
  return (
    <Section title="Answer quality" lead={`${test.right} of ${test.n} test questions passed every check on the live site.`}>
      <p className="max-w-[60ch] text-sm text-muted">
        One run on {fmtDay(test.run_at)}, version {test.server_version}. The questions are the project's own, worded the way a recruiter,
        an engineer or a student would type them. They were set apart before any code was changed. None come from visitors.
      </p>
      <p className="max-w-[60ch] text-sm text-muted">
        A question passes when the live lookup, the number, the expected word or the refusal is the one it should be. These are simple
        checks, so a weak answer can still pass.
      </p>
      <KindsOfQuestion test={test} />
      <p className="max-w-[60ch] text-sm text-muted">
        In {test.lookup_only} of the {test.n - test.right} misses the answer was right, but Diablo also ran a live lookup that it did not
        need.
      </p>
      {match && (
        <ul>
          <Meter
            label="Job match: checks on made-up job descriptions"
            share={match.right / match.n}
            value={`${match.right} of ${match.n}`}
            note={matchNote(match)}
          />
        </ul>
      )}
      <p className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
        <ExternalLink href={LINKS.testingDoc}>How this is measured</ExternalLink>
        <ExternalLink href={LINKS.answerResults}>Every question and its result</ExternalLink>
      </p>
    </Section>
  )
}
