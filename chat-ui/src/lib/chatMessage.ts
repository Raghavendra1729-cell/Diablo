import { ApiError, isAbort, StreamStalled } from '@/api/client'
import type { AnswerTiming, BookingDetails, ChatResult, ChatUi, ReplyKind, Source, Stage, StreamEvent } from '@/api/types'
import {
  ANSWER_CUT_OFF,
  GENERIC_FAILURE,
  MODEL_UNAVAILABLE,
  OFFLINE,
  UNREACHABLE,
  rateLimitMessage,
  streamErrorMessage,
} from '@/lib/chatErrors'
import { toLimit, type Limit } from '@/lib/limits'

// 'unanswered' is set on user messages only, so history can skip them.
export type MessageState =
  | 'streaming'
  | 'done'
  | 'notice'
  | 'error'
  | 'cutoff'
  | 'stopped'
  | 'unanswered'

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  createdAt: number
  state: MessageState
  note?: string
  requestId?: string
  sources?: Source[]
  ui?: ChatUi | null
  bookingConfirmed?: boolean
  bookingDetails?: BookingDetails | null
  retryText?: string
  // Set when a limit stopped the question; the notice counts down to its end.
  limit?: Limit
  timing?: AnswerTiming
  tools?: string[]
  searchedRepos?: number | null
  kind?: ReplyKind
}

export function newTurn(id: number, message: string, now: number): [ChatMessage, ChatMessage] {
  return [
    { id, role: 'user', content: message, createdAt: now, state: 'done' },
    { id: id + 1, role: 'assistant', content: '', createdAt: now, state: 'streaming' },
  ]
}

export function announcementFor(last: ChatMessage | undefined, stage: Stage | null): string {
  if (stage) return stageText(stage)
  if (last?.role !== 'assistant') return ''
  switch (last.state) {
    case 'done':
      return 'Answer ready'
    case 'notice':
    case 'error':
      return last.content
    case 'cutoff':
      return last.note ?? 'The answer was cut off.'
    case 'stopped':
      return 'Stopped.'
    default:
      return ''
  }
}

export const stageText = (stage: Stage | null) =>
  stage === 'writing' ? 'Writing the answer' : 'Searching his notes and repositories'

export function isNonAnswer(m: ChatMessage): boolean {
  return m.role === 'assistant' && m.state === 'done' && m.kind !== undefined && m.kind !== 'answer'
}

export function isTooLongAnswer(result: ChatResult): boolean {
  return result.truncated
}

function messageForFailure(err: unknown): string {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return OFFLINE
  if (err instanceof TypeError || err instanceof StreamStalled) return UNREACHABLE
  if (err instanceof ApiError) {
    if (err.status === 429) return rateLimitMessage(err.retryAfter, err.reason)
    if (err.status === 503) return MODEL_UNAVAILABLE
  }
  return GENERIC_FAILURE
}

export function applyStreamEvent(
  event: Exclude<StreamEvent, { type: 'status' }>,
  streamed: string,
  message: string,
  now: number = Date.now(),
): Partial<ChatMessage> {
  switch (event.type) {
    case 'meta':
      return { requestId: event.requestId }
    case 'token':
      return { content: streamed + event.text }
    case 'sources':
      return { sources: event.sources }
    case 'done':
      return {
        content: event.result.response,
        kind: event.result.kind,
        state: isTooLongAnswer(event.result) ? 'cutoff' : 'done',
        note: isTooLongAnswer(event.result) ? ANSWER_CUT_OFF : undefined,
        ui: event.result.ui,
        bookingConfirmed: event.result.bookingConfirmed,
        bookingDetails: event.result.bookingDetails,
        timing: event.result.timing ?? undefined,
        tools: event.result.tools,
        searchedRepos: event.result.searchedRepos,
      }
    case 'error': {
      const retryText = event.error.retryable ? message : undefined
      const text = streamErrorMessage(event.error)
      if (streamed) return { state: 'cutoff', note: text, retryText }
      const { code, reason, retry_after } = event.error
      if (code !== 'rate_limited' && code !== 'model_busy') return { content: text, state: 'error', retryText }
      const limit = toLimit(code === 'model_busy' ? code : reason, retry_after, now)
      return { content: text, state: 'notice', retryText: message, limit }
    }
  }
}

// Returns the patch for the reply, or null when the empty reply should be removed.
export function failureOutcome(
  err: unknown,
  streamed: string,
  message: string,
  now: number = Date.now(),
): Partial<ChatMessage> | null {
  if (isAbort(err)) return streamed ? { state: 'stopped', retryText: message } : null
  if (streamed) return { state: 'cutoff', retryText: message }
  const failure = { content: messageForFailure(err), retryText: message }
  return err instanceof ApiError && err.status === 429
    ? { ...failure, state: 'notice', limit: toLimit(err.reason, err.retryAfter, now) }
    : { ...failure, state: 'error' }
}
