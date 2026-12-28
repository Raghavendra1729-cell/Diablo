export type SourceKind = 'profile' | 'doc' | 'repo_card' | 'file_card' | 'code'
export type SourceOrigin = 'own' | 'third_party'

// As backend/src/retrieval/citations.py builds it. Keep the two in step by hand.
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

// Measured on the server, in ms. firstToken and total count from the request; firstToken is null when the
// model was not called, and search is 0 when nothing was searched.
export interface AnswerTiming {
  search: number
  firstToken: number | null
  total: number
}

export interface ChatResult {
  response: string
  kind: ReplyKind
  ui: ChatUi | null
  bookingConfirmed: boolean
  bookingDetails: BookingDetails | null
  truncated: boolean
  timing: AnswerTiming | null
  tools: string[]
  // How many repositories the search looked in; null when there was no search.
  searchedRepos: number | null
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
  // Missing on traces from before these were stored.
  kind?: SourceKind
  used?: boolean
}

export interface Trace {
  request_id: string
  channel: string
  created_at: string
  stages: { name: string; ms: number }[]
  // Finer times inside a stage; empty on older traces.
  parts: { name: string; ms: number; part_of: string }[]
  total_ms?: number | null
  chunks: TraceChunk[]
  tools: { name: string; ok: boolean; ms: number }[]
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
  features: { booking: boolean; voice: boolean; voice_number?: string | null; live_metrics_url?: string }
  // What the charts draw. Optional so an older backend still renders.
  history?: {
    kept_days: number
    // The last UTC days, oldest first.
    answers_by_day: { day: string; answers: number }[] | null
    // Answers that took 0 to 1 s, 1 to 2 s and so on; the last number is everything slower.
    answers_by_second: number[] | null
  }
  // New in the live-data release. Optional so an older backend still renders.
  usage?: { answers_24h: number | null; answers_7d: number | null; answers_total: number | null } | null
  tools?: {
    calls_7d: number | null
    ok_7d: number | null
    success_rate_7d: number | null
    by_tool: { name: string; calls: number; ok: number }[]
  } | null
  webhooks?: { enabled: boolean; last_received_at: string | null; received_7d: number | null } | null
  // Test runs on the live site. Null while there is no result.
  answer_eval?: LiveRun | null
  match_eval?: LiveRun | null
}

interface Score {
  right: number
  n: number
}

export interface LiveRun extends Score {
  groups: Record<string, Score>
  // Misses whose answer was right, with a live lookup too many.
  lookup_only: number
  run_at: string
  server_version: string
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
