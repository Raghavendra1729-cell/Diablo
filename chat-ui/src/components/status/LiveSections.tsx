import { useState } from 'react'
import type { IndexRepo, LiveProfile, LiveReport, ServiceStatus } from '@/api/types'
import { DASH, fmtClock, fmtSeconds, NOT_MEASURED, relativeTime } from '@/lib/format'
import { repoName } from '@/lib/sources'
import { Metric } from './Metric'
import { Section } from './Section'

function Glance({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-surface px-4 py-3">
      <dd className="font-mono text-lg tabular-nums text-ink">{value}</dd>
      <dt className="text-xs text-muted">{label}</dt>
    </div>
  )
}

// Four numbers a reader can take in at once, none of which goes blank on a day without visitors. The full list is further down.
export function GlanceStrip({ status }: { status: ServiceStatus }) {
  const p50 = status.index.push_to_searchable_s.p50
  const hit = status.eval?.holdout_hit_rate
  return (
    <dl className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-box border border-line bg-line sm:grid-cols-4">
      <Glance label="Repositories indexed" value={status.index.repos?.toString() ?? DASH} />
      <Glance label="Answers, all time" value={status.usage?.answers_total?.toString() ?? DASH} />
      <Glance label="Push to searchable, median" value={p50 == null ? DASH : fmtSeconds(p50)} />
      <Glance label="Retrieval hit rate" value={hit == null ? DASH : hit.toFixed(2)} />
    </dl>
  )
}

function profileValue(p: LiveProfile): string {
  if (!p.ok) return 'unavailable'
  const parts = [p.rating != null ? `rating ${p.rating}` : null, p.max_rating != null ? `max ${p.max_rating}` : null, p.solved != null ? `${p.solved} solved` : null].filter(Boolean)
  return parts.length ? parts.join(', ') : 'no rating yet'
}

export function LiveSection({ live, failed }: { live: LiveReport | null; failed: boolean }) {
  if (!live) {
    return (
      <Section title="Live sources">
        <Metric label="Coding profiles and GitHub" how="Fetched from the public sites when Diablo needs them, cached for 5 minutes." value={failed ? 'not available' : 'loading'} empty />
      </Section>
    )
  }
  const push = live.github?.latest_push
  return (
    <Section title="Live sources">
      {(live.cp ?? []).map((p) => (
        <Metric
          key={p.site}
          label={
            <a href={p.url} target="_blank" rel="noreferrer" className="rounded-control hover:text-accent hover:underline">
              {p.label}
              <span className="sr-only"> profile, opens in a new tab</span>
            </a>
          }
          how={`Read from the public profile of ${p.handle}. Fetched at ${fmtClock(p.fetched_at ?? live.fetched_at)}.`}
          value={profileValue(p)}
          empty={!p.ok}
          mono
        />
      ))}
      <Metric
        label="GitHub, latest push"
        how={`Most recent push to any public repository. Public repositories: ${live.github?.public_repos ?? NOT_MEASURED}. Fetched at ${fmtClock(live.fetched_at)}.`}
        value={
          push ? (
            <a href={push.url} target="_blank" rel="noreferrer" className="rounded-control hover:text-accent hover:underline">
              {push.repo}, {relativeTime(push.pushed_at)}
            </a>
          ) : (
            NOT_MEASURED
          )
        }
        empty={!push}
      />
    </Section>
  )
}

function repoState(r: IndexRepo): string {
  if (r.status === 'indexing') return 'indexing now'
  if (r.status === 'failed') return 'failed'
  if (!r.indexed_at) return 'waiting to be indexed'
  return `${relativeTime(r.indexed_at)}${r.indexed_sha ? `, ${r.indexed_sha.slice(0, 7)}` : ''}`
}

const newestFirst = (a: IndexRepo, b: IndexRepo) =>
  (b.indexed_at ? new Date(b.indexed_at).getTime() : -Infinity) - (a.indexed_at ? new Date(a.indexed_at).getTime() : -Infinity)

const REPOS_SHOWN = 5

export function ReposSection({ repos }: { repos: IndexRepo[] }) {
  const [expanded, setExpanded] = useState(false)
  if (repos.length === 0) return null
  const sorted = [...repos].sort(newestFirst)
  const shown = expanded ? sorted : sorted.filter((r, i) => i < REPOS_SHOWN || r.status === 'failed')
  return (
    <>
      <Section title="Indexed repositories" note="When the search index last caught up with each repository, and the commit it holds.">
        {shown.map((r) => (
          <Metric
            key={r.full_name}
            label={repoName(r.full_name)}
            value={repoState(r)}
            empty={!r.indexed_at}
            tone={r.status === 'failed' ? 'danger' : undefined}
            mono
          />
        ))}
      </Section>
      {shown.length < sorted.length && (
        <button type="button" onClick={() => setExpanded(true)} className="mt-2 cursor-pointer rounded-control py-1 text-sm font-medium text-accent underline-offset-4 hover:underline">
          Show all {sorted.length}
        </button>
      )}
    </>
  )
}
