import type { IndexStatus, ServiceStatus } from '@/api/types'
import { fmtMs, fmtPercent, fmtScore, fmtSeconds, NOT_MEASURED, relativeTime } from '@/lib/format'
import { Section } from './Section'
import { Metric } from './Metric'

interface StatusProps {
  status: ServiceStatus
}

interface FreshnessProps extends StatusProps {
  index: IndexStatus | null
}

const text = (v: string | null | undefined) => v ?? NOT_MEASURED
const count = (v: number | null | undefined) => v ?? NOT_MEASURED

export const METHOD_URL = 'https://github.com/Raghavendra1729-cell/Diablo/blob/main/docs/TESTING.md'

export function UsageSection({ status }: StatusProps) {
  const u = status.usage
  return (
    <Section title="Usage">
      <Metric label="Answers, last 24 h" how="Chat answers sent to visitors in the last 24 hours, counted from the request log." value={count(u?.answers_24h)} empty={u?.answers_24h == null} />
      <Metric label="Answers, last 7 days" how="Chat answers sent to visitors in the last 7 days." value={count(u?.answers_7d)} empty={u?.answers_7d == null} />
      <Metric label="Answers, all time" how="Every chat answer in the request log." value={count(u?.answers_total)} empty={u?.answers_total == null} />
    </Section>
  )
}

export function ToolsSection({ status }: StatusProps) {
  const t = status.tools
  return (
    <Section title="Tools">
      <Metric label="Tool calls, last 7 days" how="Times Diablo looked something up live (coding profiles, GitHub, calendar) while answering." value={count(t?.calls_7d)} empty={t?.calls_7d == null} />
      <Metric label="Success rate, last 7 days" how="Share of those calls that returned a result without an error." value={fmtPercent(t?.success_rate_7d)} empty={t?.success_rate_7d == null} />
      {t?.by_tool.map((row) => (
        <Metric key={row.name} label={row.name} how="Successful calls out of all calls to this tool in the last 7 days." value={`${row.ok} of ${row.calls} ok`} mono />
      ))}
    </Section>
  )
}

function Webhooks({ status }: StatusProps) {
  const w = status.webhooks
  return (
    <>
      <Metric label="GitHub webhook" how="Whether GitHub is set up to tell Diablo about every push, so new code is indexed without waiting." value={w ? (w.enabled ? 'on' : 'off') : NOT_MEASURED} empty={!w} tone={w?.enabled ? 'ok' : undefined} />
      <Metric label="Last webhook received" how="When GitHub last sent a push event to Diablo." value={text(w?.last_received_at && relativeTime(w.last_received_at))} empty={!w?.last_received_at} />
      <Metric label="Webhooks, last 7 days" how="Push events received from GitHub in the last 7 days." value={count(w?.received_7d)} empty={w?.received_7d == null} />
    </>
  )
}

export function FreshnessSection({ status, index }: FreshnessProps) {
  const push = status.index.push_to_searchable_s
  return (
    <Section title="Freshness">
      <Metric label="Repos indexed" how="Repositories with a finished index run, counted from the index table." value={status.index.repos ?? NOT_MEASURED} empty={status.index.repos == null} />
      <Metric
        label="Last indexed"
        how="Time of the most recent finished index run across all repositories."
        value={text(status.index.last_indexed_at && relativeTime(status.index.last_indexed_at))}
        empty={!status.index.last_indexed_at}
      />
      <Metric label="Push to searchable, p50" how="Median seconds from a GitHub push to the new code being searchable, over the last n pushes." value={fmtSeconds(push.p50 ?? null)} empty={push.p50 == null} />
      <Metric label="Push to searchable, p95" how="95th percentile seconds from a GitHub push to the new code being searchable, over the last n pushes." value={fmtSeconds(push.p95 ?? null)} empty={push.p95 == null} />
      <Metric label="Pushes measured (n)" how="How many pushes the two numbers above are based on." value={push.n} />
      <Webhooks status={status} />
      {index && (
        <Metric
          label="Index jobs"
          how="Jobs waiting, running and failed in the indexing queue right now."
          value={`${index.jobs.queued} queued, ${index.jobs.running} running, ${index.jobs.failed} failed`}
        />
      )}
    </Section>
  )
}

export function QualitySection({ status }: StatusProps) {
  const e = status.eval
  const none = !e
  const te = status.tool_eval
  const at = e ? `@${e.k}` : ''
  return (
    <>
      <Section title="Quality">
        <Metric label={`Hit rate${at}`} how={`Share of held-out eval questions where an expected file or card was among the top ${e?.k ?? 'k'} results.`} value={fmtScore(e?.holdout_hit_rate)} empty={none} />
        <Metric label={`MRR${at}`} how="Mean reciprocal rank: 1 divided by the position of the first expected result, averaged over the held-out questions." value={fmtScore(e?.holdout_mrr)} empty={none} />
        <Metric label="Held-out questions" how="How many questions the hit rate and MRR are measured on. They are never used for tuning." value={e?.holdout_n ?? NOT_MEASURED} empty={none} />
        <Metric label="Code read" how={`Share of ${e?.code_read_n ?? 'the'} code questions where search plus the file read put the expected fact in front of the model.`} value={fmtScore(e?.code_read_hit_rate)} empty={none} />
        <Metric label="Commit" how="Git commit of the code that the last eval run tested." value={text(e?.git_sha.slice(0, 7))} empty={none} mono />
        <Metric label="Right tool chosen" how={`Share of ${te?.n ?? 'the'} tool-use test questions where Diablo called the expected tool.`} value={fmtPercent(te?.tool_selection_accuracy)} empty={te?.tool_selection_accuracy == null} />
        <Metric label="Live facts in the answer" how="Share of tool-use test answers that quoted the live value the tool returned." value={fmtPercent(te?.live_fact_rate)} empty={te?.live_fact_rate == null} />
        <Metric label="Tool-use eval run" how="When the tool-use test set was last run, and on which commit." value={te ? `${relativeTime(te.run_at)}, ${te.git_sha.slice(0, 7)}` : NOT_MEASURED} empty={!te} />
      </Section>
      <p className="mt-3 text-sm">
        <a href={METHOD_URL} target="_blank" rel="noreferrer" className="rounded-control text-accent hover:underline">
          How these are measured<span className="sr-only"> (opens in a new tab)</span>
        </a>
      </p>
    </>
  )
}

export function SpeedSection({ status }: StatusProps) {
  const l = status.latency_ms
  return (
    <Section title="Speed">
      <Metric label="First token, p50" how="Median time from sending a question to the first word of the answer, over recent chats." value={fmtMs(l.first_token.p50 ?? null)} empty={l.first_token.p50 == null} />
      <Metric label="First token, p95" how="95th percentile time to the first word of the answer, over recent chats." value={fmtMs(l.first_token.p95 ?? null)} empty={l.first_token.p95 == null} />
      <Metric label="Total, p50" how="Median time from sending a question to the finished answer, over recent chats." value={fmtMs(l.total.p50 ?? null)} empty={l.total.p50 == null} />
      <Metric label="Total, p95" how="95th percentile time to the finished answer, over recent chats." value={fmtMs(l.total.p95 ?? null)} empty={l.total.p95 == null} />
      <Metric label="Chats measured (n)" how="How many chats the four numbers above are based on." value={l.n} />
    </Section>
  )
}

export function ProvidersSection({ status }: StatusProps) {
  const p = status.providers
  const gateway = p.gateway.url_configured ? p.gateway.state : 'not configured'
  return (
    <Section title="Model providers">
      <Metric label="Gateway" how="Read from the model gateway's status endpoint." value={gateway} empty={!p.gateway.url_configured} tone={p.gateway.state === 'up' ? 'ok' : 'danger'} />
      {p.gateway.providers?.map((m) => (
        <Metric key={m.name} label={m.name} how="Whether the gateway currently sees this provider as healthy." tone={m.healthy ? 'ok' : 'danger'} value={`${m.healthy ? 'healthy' : 'down'}${m.last_seen ? `, seen ${relativeTime(m.last_seen)}` : ''}`} />
      ))}
      <Metric label="Fallbacks in 24 h" how="Answers that went to the direct provider because the gateway failed, in the last 24 hours." value={p.fallbacks_24h ?? NOT_MEASURED} empty={p.fallbacks_24h == null} />
      {p.errors_24h && <Metric label="Model down errors in 24 h" how="Chats that failed because the model server was down, in the last 24 hours." value={p.errors_24h.model_unavailable ?? 0} />}
      {p.errors_24h && <Metric label="Model busy errors in 24 h" how="Chats that were told to retry because the model did not start answering in time, in the last 24 hours." value={p.errors_24h.model_busy ?? 0} />}
    </Section>
  )
}

export function FeaturesSection({ status }: StatusProps) {
  const f = status.features
  return (
    <Section title="Features">
      <Metric label="Booking" how="Available when a Cal.com key is configured on the server." value={f.booking ? 'available' : 'not available'} tone="ok" empty={!f.booking} />
      <Metric label="Voice" how="Available when the voice endpoint is configured on the server." value={f.voice ? `available${f.voice_number ? `, ${f.voice_number}` : ''}` : 'not available'} tone="ok" empty={!f.voice} />
    </Section>
  )
}
