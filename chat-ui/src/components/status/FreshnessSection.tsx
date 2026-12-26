import type { IndexRepo, IndexStatus, ServiceStatus } from '@/api/types'
import { count, fmtSeconds, NOT_MEASURED, plural, relativeTime } from '@/lib/format'
import { repoName } from '@/lib/sources'
import { Metric } from './Metric'
import { More, Rows, Section } from './Section'

function repoState(r: IndexRepo): string {
  if (r.status === 'indexing') return 'indexing now'
  if (r.status === 'failed') return 'failed'
  if (!r.indexed_at) return 'waiting to be indexed'
  return `${relativeTime(r.indexed_at)}${r.indexed_sha ? `, ${r.indexed_sha.slice(0, 7)}` : ''}`
}

const time = (r: IndexRepo) => (r.indexed_at ? new Date(r.indexed_at).getTime() : -Infinity)
// A failed repository comes first, because it is the one to look at.
const failedThenNewest = (a: IndexRepo, b: IndexRepo) =>
  Number(b.status === 'failed') - Number(a.status === 'failed') || time(b) - time(a)

function Repositories({ repos }: { repos: IndexRepo[] }) {
  const failed = repos.filter((r) => r.status === 'failed').length
  return (
    <More label={`All ${repos.length} repositories${failed ? `, ${failed} failed` : ''}`}>
      <Rows>
        {[...repos].sort(failedThenNewest).map((r) => (
          <Metric key={r.full_name} label={repoName(r.full_name)} value={repoState(r)} empty={!r.indexed_at} tone={r.status === 'failed' ? 'danger' : undefined} mono />
        ))}
      </Rows>
    </More>
  )
}

export function FreshnessSection({ status, index }: { status: ServiceStatus; index: IndexStatus | null }) {
  const { repos, last_indexed_at: last, push_to_searchable_s: push } = status.index
  const hooks = status.webhooks
  const jobs = index?.jobs
  return (
    <Section
      title="Freshness"
      lead={push.p50 === null ? 'No push has been measured yet.' : `Half of Linga's pushes to GitHub can be searched within ${fmtSeconds(push.p50)}.`}
    >
      <Rows>
        <Metric label="Repositories indexed" value={count(repos)} empty={repos === null} mono />
        <Metric label="Last indexed" value={last ? relativeTime(last) : NOT_MEASURED} empty={!last} mono />
        <Metric
          label="Push to searchable, 95 of 100"
          how={`GitHub tells Diablo about each push, and only the changed files are indexed again. ${plural(push.n, 'push', 'pushes')} in the last 30 days.`}
          value={fmtSeconds(push.p95)}
          empty={push.p95 === null}
          mono
        />
      </Rows>
      <More label="Webhook and queue">
        <Rows>
          <Metric label="GitHub webhook" how="GitHub sends each push to Diablo." value={hooks ? (hooks.enabled ? 'on' : 'off') : NOT_MEASURED} empty={!hooks} mono />
          <Metric label="Last push received" value={hooks?.last_received_at ? relativeTime(hooks.last_received_at) : NOT_MEASURED} empty={!hooks?.last_received_at} mono />
          <Metric label="Pushes received, last 7 days" value={count(hooks?.received_7d)} empty={hooks?.received_7d == null} mono />
          {jobs && <Metric label="Index jobs" value={`${count(jobs.queued)} waiting, ${count(jobs.running)} running, ${count(jobs.failed)} failed`} mono />}
        </Rows>
      </More>
      {index && index.repos.length > 0 && <Repositories repos={index.repos} />}
    </Section>
  )
}
