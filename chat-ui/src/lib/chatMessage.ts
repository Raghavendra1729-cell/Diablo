import { ApiError, isAbort } from '@/api/client'
import type { BookingDetails, ChatResult, ChatUi, Source, Stage, StreamEvent } from '@/api/types'
import { ANSWER_CUT_OFF,
  GENERIC_FAILURE,
  MODEL_UNAVAILABLE,
  OFFLINE,
  UNREACHABLE,
  rateLimitMessage,
  streamErrorMessage,
} from '@/lib/chatErrors'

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
  // True once the 'retrieving' stage was seen, so an empty source list means "searched, found nothing".
  searched?: boolean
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

// The backend sends an empty source list exactly when it treats the reply as a refusal
// or an "I don't know" (docs/API.md). A reply that never searched (a greeting) is not one.
export function isNonAnswer(m: ChatMessage): boolean {
  return (
    m.role === 'assistant' &&
    m.state === 'done' &&
    m.searched === true &&
    Array.isArray(m.sources) &&
    m.sources.length === 0 &&
    !m.ui &&
    !m.bookingConfirmed
  )
}

export function isTooLongAnswer(result: ChatResult): boolean {
  return result.truncated
}

function messageForFailure(err: unknown): string {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return OFFLINE
  if (err instanceof TypeError) return UNREACHABLE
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
        state: isTooLongAnswer(event.result) ? 'cutoff' : 'done',
        note: isTooLongAnswer(event.result) ? ANSWER_CUT_OFF : undefined,
        ui: event.result.ui,
        bookingConfirmed: event.result.bookingConfirmed,
        bookingDetails: event.result.bookingDetails,
      }
    case 'error': {
      const retryText = event.error.retryable ? message : undefined
      const text = streamErrorMessage(event.error)
      if (streamed) return { state: 'cutoff', note: text, retryText }
      const state = event.error.code === 'rate_limited' || event.error.code === 'model_busy' ? 'notice' : 'error'
      return { content: text, state, retryText }
    }
  }
}

// Returns the patch for the reply, or null when the empty reply should be removed.
export function failureOutcome(
  err: unknown,
  streamed: string,
  message: string,
): Partial<ChatMessage> | null {
  if (isAbort(err)) return streamed ? { state: 'stopped', retryText: message } : null
  if (streamed) return { state: 'cutoff', retryText: message }
  const state = err instanceof ApiError && err.status === 429 ? 'notice' : 'error'
  return { content: messageForFailure(err), state, retryText: message }
}
