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

export type ChatUi = { type: 'calendar' } | { type: 'booking'; date: string; slots: string[] }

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
      url_configured: boolean; state: 'up' | 'down' | 'unknown'
      providers: { name: string; healthy: boolean; last_seen: string | null }[] | null
    }
    fallbacks_24h: number | null
    errors_24h?: { model_unavailable?: number; model_busy?: number; rate_limited?: number } | null
  }
  features: { booking: boolean; voice: boolean; voice_number?: string | null }
}
