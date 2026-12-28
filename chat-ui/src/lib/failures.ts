import { ApiError, StreamFailed, StreamStalled } from '@/api/client'
import type { StreamError } from '@/api/types'
import { toLimit, type Limit } from '@/lib/limits'

// What the visitor reads when a request ended without a result. With a limit the notice counts down to its end.
export interface Failure {
  text: string
  limit?: Limit
}

function wait(seconds: number): string {
  if (seconds > 7200) return `about ${Math.round(seconds / 3600)} hours`
  if (seconds > 120) return `about ${Math.round(seconds / 60)} minutes`
  return `${seconds} ${seconds === 1 ? 'second' : 'seconds'}`
}

export function rateLimitMessage(retryAfter: number | null, reason?: string): string {
  const who =
    reason === 'budget_exceeded'
      ? 'Diablo has used up its model budget for today.'
      : reason === 'user_rate_limit_exceeded'
        ? 'You are sending messages too fast.'
        : 'Too many requests.'
  if (retryAfter === null) return `${who} Try again in a moment.`
  return `${who} Try again in ${wait(Math.ceil(retryAfter))}.`
}

export const MODEL_UNAVAILABLE = 'The model is unavailable right now. Please try again.'
export const OFFLINE = 'You are offline. Your text is kept here; retry once the connection is back.'
export const UNREACHABLE = 'Diablo could not be reached. Check the connection and retry.'
export const GENERIC_FAILURE = 'Diablo could not complete that request. Your text was not lost.'
export const ANSWER_CUT_OFF = 'This answer hit the length limit and stops early. Ask a narrower question for the rest.'

function streamErrorMessage(error: StreamError): string {
  if (error.code === 'rate_limited') return rateLimitMessage(error.retry_after, error.reason)
  if (error.code === 'model_unavailable') return MODEL_UNAVAILABLE
  return error.message || GENERIC_FAILURE
}

// The server said in an error event why there is no result.
export function reportedFailure(error: StreamError, now: number = Date.now()): Failure {
  const text = streamErrorMessage(error)
  if (error.code === 'model_busy') return { text, limit: toLimit(error.code, error.retry_after, now) }
  if (error.code === 'rate_limited') return { text, limit: toLimit(error.reason, error.retry_after, now) }
  return { text }
}

export function requestFailure(err: unknown, now: number = Date.now()): Failure {
  if (err instanceof StreamFailed) return reportedFailure(err.error, now)
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return { text: OFFLINE }
  if (err instanceof TypeError || err instanceof StreamStalled) return { text: UNREACHABLE }
  if (err instanceof ApiError && err.status === 429) {
    return { text: rateLimitMessage(err.retryAfter, err.reason), limit: toLimit(err.reason, err.retryAfter, now) }
  }
  if (err instanceof ApiError && err.status === 503) return { text: MODEL_UNAVAILABLE }
  return { text: GENERIC_FAILURE }
}
