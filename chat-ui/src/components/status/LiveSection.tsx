import type { LiveProfile, LiveReport } from '@/api/types'
import { ExternalLink } from '@/components/ExternalLink'
import { fmtClock, NOT_MEASURED, relativeTime } from '@/lib/format'
import { Metric } from './Metric'
import { Rows, Section } from './Section'

const PLAIN = 'text-ink decoration-line hover:text-accent'

function profileValue(p: LiveProfile): string {
  if (!p.ok) return 'unavailable'
  const parts = [p.rating != null ? `rating ${p.rating}` : null, p.max_rating != null ? `max ${p.max_rating}` : null, p.solved != null ? `${p.solved} solved` : null].filter(Boolean)
  return parts.length ? parts.join(', ') : 'no rating yet'
}

function leadFor(live: LiveReport | null, failed: boolean): string {
  if (!live) return failed ? 'The public profiles could not be read right now.' : 'Reading the public profiles.'
  const push = live.github?.latest_push
  return push ? `Linga's latest push was to ${push.repo}, ${relativeTime(push.pushed_at)}.` : "What Diablo reads from Linga's public profiles."
}

export function LiveSection({ live, failed }: { live: LiveReport | null; failed: boolean }) {
  return (
    <Section title="Public profiles" lead={leadFor(live, failed)}>
      {live && (
        <Rows>
          {live.cp.map((p) => (
            <Metric
              key={p.site}
              label={<ExternalLink href={p.url} className={PLAIN}>{p.label}</ExternalLink>}
              how={`Public profile of ${p.handle}, read at ${fmtClock(p.fetched_at ?? live.fetched_at)}.`}
              value={profileValue(p)}
              empty={!p.ok}
              mono
            />
          ))}
          {live.github && (
            <Metric
              label={live.github.latest_push ? <ExternalLink href={live.github.latest_push.url} className={PLAIN}>GitHub</ExternalLink> : 'GitHub'}
              how={`Read at ${fmtClock(live.fetched_at)}.`}
              value={live.github.public_repos === null ? NOT_MEASURED : `${live.github.public_repos} public repositories`}
              empty={live.github.public_repos === null}
              mono
            />
          )}
        </Rows>
      )}
    </Section>
  )
}
