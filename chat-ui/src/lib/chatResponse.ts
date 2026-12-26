import type { AnswerTiming, BookingDetails, ChatResult, ChatUi, ReplyKind, Source, SourceKind } from '@/api/types'

const KINDS = ['profile', 'doc', 'repo_card', 'file_card', 'code']
const TIME_PATTERN = /^(?:[01]\d|2[0-3]):[0-5]\d$/

type Obj = Record<string, unknown>

function isObject(value: unknown): value is Obj {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function parseUi(ui: unknown): ChatUi | null {
  if (ui === null || ui === undefined) return null
  if (!isObject(ui) || (ui.type !== 'calendar' && ui.type !== 'confirm' && ui.type !== 'booking')) {
    throw new Error('The server returned an invalid interface action.')
  }
  if (ui.type !== 'booking') return { type: ui.type }
  const { date, slots } = ui
  if (
    typeof date !== 'string' ||
    !Array.isArray(slots) ||
    slots.some((slot) => typeof slot !== 'string' || !TIME_PATTERN.test(slot))
  ) {
    throw new Error('The server returned invalid booking availability.')
  }
  return { type: 'booking', date, slots: slots as string[] }
}

function parseBooking(details: unknown): BookingDetails {
  if (!isObject(details)) throw new Error('The booking confirmation was incomplete.')
  const { booking_id, date, time, email, meet_url } = details
  if (
    typeof booking_id !== 'string' ||
    typeof date !== 'string' ||
    typeof time !== 'string' ||
    typeof email !== 'string'
  ) {
    throw new Error('The booking confirmation was malformed.')
  }
  return { booking_id, date, time, email, meet_url: typeof meet_url === 'string' ? meet_url : null }
}

function parseTiming(latency: unknown): AnswerTiming | null {
  if (!isObject(latency) || typeof latency.total !== 'number') return null
  const ms = (value: unknown) => (typeof value === 'number' ? value : 0)
  // A newer backend splits retrieve into search and read_code; an older one has only retrieve.
  const split = 'search' in latency || 'read_code' in latency
  return {
    search: ms(split ? latency.search : latency.retrieve),
    firstToken: typeof latency.first_token === 'number' ? latency.first_token : null,
    total: latency.total,
  }
}

const REPLY_KINDS: ReplyKind[] = ['answer', 'private', 'not_covered', 'off_topic']

export function parseChatResponse(data: unknown): ChatResult {
  if (!isObject(data) || typeof data.response !== 'string' || !data.response.trim()) {
    throw new Error('The server returned an invalid chat response.')
  }
  const ui = parseUi(data.ui)
  const bookingConfirmed = Boolean(data.booking_confirmed)
  return {
    response: data.response.trim(),
    kind: REPLY_KINDS.includes(data.kind as ReplyKind) ? (data.kind as ReplyKind) : 'answer',
    ui,
    bookingConfirmed,
    bookingDetails: bookingConfirmed ? parseBooking(data.booking_details) : null,
    truncated: data.truncated === true,
    timing: parseTiming(data.latency_ms),
    tools: Array.isArray(data.tools) ? data.tools.filter((name) => typeof name === 'string') : [],
    searchedRepos: typeof data.searched_repos === 'number' ? data.searched_repos : null,
  }
}

export function parseSources(data: unknown): Source[] {
  if (!Array.isArray(data)) return []
  const out: Source[] = []
  for (const item of data) {
    if (!isObject(item)) continue
    const { repo, path, sha, url, start_line, end_line, score, kind, origin } = item
    if (
      typeof repo !== 'string' ||
      typeof path !== 'string' ||
      typeof url !== 'string' ||
      typeof start_line !== 'number' ||
      typeof end_line !== 'number'
    ) {
      continue
    }
    out.push({
      repo,
      path,
      url,
      start_line,
      end_line,
      sha: typeof sha === 'string' ? sha : '',
      score: typeof score === 'number' ? score : 0,
      ...(typeof kind === 'string' && KINDS.includes(kind) ? { kind: kind as SourceKind } : {}),
      ...(origin === 'own' || origin === 'third_party' ? { origin } : {}),
    })
  }
  return out
}
