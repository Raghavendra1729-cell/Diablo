import { ApiError, StreamFailed, StreamStalled } from '@/api/client'
import type { StreamError } from '@/api/types'
import { toLimit, type Limit } from '@/lib/limits'

// What the visitor reads when a request ended without a result. With a limit the notice counts down to its end.
export interface Failure {
  text: string
  limit?: Limit
}

export const MODEL_UNAVAILABLE = 'The model is unavailable right now. Please try again.'
export const OFFLINE = 'You are offline. Your text is kept here; retry once the connection is back.'
export const UNREACHABLE = 'Diablo could not be reached. Check the connection and retry.'
export const GENERIC_FAILURE = 'Diablo could not complete that request. Your text was not lost.'
export const ANSWER_CUT_OFF = 'This answer hit the length limit and stops early. Ask a narrower question for the rest.'

function streamErrorMessage(error: StreamError): string {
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
  if (err instanceof ApiError && err.status === 503) return { text: MODEL_UNAVAILABLE }
  return { text: GENERIC_FAILURE }
}
