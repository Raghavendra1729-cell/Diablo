import { isAbort } from '@/api/client'
import type { AnswerTiming, BookingDetails, ChatUi, ReplyKind, Source, Stage, StreamEvent } from '@/api/types'
import { ANSWER_CUT_OFF, reportedFailure, requestFailure } from '@/lib/failures'
import type { Limit } from '@/lib/limits'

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
        state: 'done',
        note: event.result.truncated ? ANSWER_CUT_OFF : undefined,
        ui: event.result.ui,
        bookingConfirmed: event.result.bookingConfirmed,
        bookingDetails: event.result.bookingDetails,
        timing: event.result.timing ?? undefined,
        tools: event.result.tools,
        searchedRepos: event.result.searchedRepos,
      }
    case 'error': {
      const { text, limit } = reportedFailure(event.error, now)
      const retryText = event.error.retryable ? message : undefined
      if (streamed) return { state: 'cutoff', note: text, retryText }
      return limit
        ? { content: text, state: 'notice', retryText: message, limit }
        : { content: text, state: 'error', retryText }
    }
  }
}

export function failureOutcome(
  err: unknown,
  streamed: string,
  message: string,
  now: number = Date.now(),
): Partial<ChatMessage> {
  if (isAbort(err)) return { state: 'stopped', retryText: message }
  if (streamed) return { state: 'cutoff', retryText: message }
  const { text, limit } = requestFailure(err, now)
  return { content: text, state: limit ? 'notice' : 'error', retryText: message, limit }
}
