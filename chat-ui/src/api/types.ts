export type SourceKind = 'profile' | 'doc' | 'repo_card' | 'file_card' | 'code'
export type SourceOrigin = 'own' | 'third_party'

// Mirrors backend/src/api/schemas.py. Keep the two in step by hand.
export interface Source {
  repo: string
  path: string
  sha: string
  start_line: number
  end_line: number
  url: string
  score: number
  kind?: SourceKind
  origin?: SourceOrigin
}

export type ChatUi = { type: 'calendar' } | { type: 'confirm' } | { type: 'booking'; date: string; slots: string[] }

export interface BookingDetails {
  booking_id: string
  date: string
  time: string
  email: string
  meet_url?: string | null
}

// What the backend says a reply is (docs/API.md, the done event).
export type ReplyKind = 'answer' | 'private' | 'not_covered' | 'off_topic'

export interface ChatResult {
  response: string
  kind: ReplyKind
  ui: ChatUi | null
  bookingConfirmed: boolean
  bookingDetails: BookingDetails | null
  truncated: boolean
}

export interface HistoryItem {
  role: 'user' | 'assistant'
  content: string
}

export type Stage = 'retrieving' | 'writing'

export interface StreamError {
  code: 'rate_limited' | 'model_busy' | 'model_unavailable' | 'internal'
  message: string
  retryable: boolean
  retry_after: number | null
  reason?: string
}

export type StreamEvent =
  | { type: 'meta'; requestId: string }
  | { type: 'status'; stage: Stage }
  | { type: 'token'; text: string }
  | { type: 'sources'; sources: Source[] }
  | { type: 'done'; result: ChatResult }
  | { type: 'error'; error: StreamError }

export interface TraceChunk {
  repo: string
  path: string
  sha: string
  start_line: number
  end_line: number
  score: number
  rank: number
}

export interface Trace {
  request_id: string
  channel: string
  created_at: string
  stages: { name: string; ms: number }[]
  chunks: TraceChunk[]
  provider: 'gateway' | 'direct' | null
  fallback: boolean
}

export interface IndexRepo {
  full_name: string
  indexed_sha: string | null
  indexed_at: string | null
  status: 'ok' | 'indexing' | 'failed' | 'pending'
}

export interface IndexStatus {
  repos: IndexRepo[]
  jobs: { queued: number; running: number; failed: number }
  chunks: number | null
}

export interface Percentiles {
  p50: number | null
  p95: number | null
}

export interface ServiceStatus {
  version: string
  index: {
    repos: number | null
    last_indexed_at: string | null
    push_to_searchable_s: Percentiles & { n: number }
  }
  eval: null | {
    git_sha: string
    run_at: string
    k: number
    holdout_n: number
    holdout_hit_rate: number
    holdout_mrr: number
    code_read_n: number
    code_read_hit_rate: number
  }
  latency_ms: { first_token: Percentiles; total: Percentiles; n: number }
  providers: {
    gateway: {
      url_configured: boolean; state: 'up' | 'down' | 'unknown' | 'off'
      providers: { name: string; healthy: boolean; last_seen: string | null }[] | null
    }
    fallbacks_24h: number | null
    errors_24h?: { model_unavailable?: number; model_busy?: number; rate_limited?: number } | null
  }
  features: { booking: boolean; voice: boolean; voice_number?: string | null }
  // New in the live-data release. Optional so an older backend still renders.
  usage?: { answers_24h: number | null; answers_7d: number | null; answers_total: number | null } | null
  tools?: {
    calls_7d: number | null
    ok_7d: number | null
    success_rate_7d: number | null
    by_tool: { name: string; calls: number; ok: number }[]
  } | null
  webhooks?: { enabled: boolean; last_received_at: string | null; received_7d: number | null } | null
  tool_eval?: null | {
    run_at: string
    git_sha: string
    n: number
    tool_selection_accuracy: number | null
    live_fact_rate: number | null
    latency_p50_ms: number | null
    latency_p95_ms: number | null
  }
}

export interface LiveProfile {
  site: 'codeforces' | 'leetcode' | 'atcoder' | 'codechef'
  label: string
  handle: string
  url: string
  ok: boolean
  rating: number | null
  max_rating: number | null
  rank: string | null
  solved: number | null
  fetched_at: string | null
}

export interface LiveReport {
  fetched_at: string | null
  cp: LiveProfile[]
  github: {
    public_repos: number | null
    latest_push: { repo: string; url: string; pushed_at: string } | null
  } | null
}
