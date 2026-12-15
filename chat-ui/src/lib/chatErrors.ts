import type { StreamError } from '@/api/types'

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
export const OFFLINE = 'You are offline. Your question is kept here; retry once the connection is back.'
export const UNREACHABLE = 'Diablo could not be reached. Check the connection and retry.'
export const GENERIC_FAILURE = 'Diablo could not complete that request. Your message was not lost.'

export function streamErrorMessage(error: StreamError): string {
  if (error.code === 'rate_limited') return rateLimitMessage(error.retry_after, error.reason)
  if (error.code === 'model_unavailable') return MODEL_UNAVAILABLE
  return error.message || GENERIC_FAILURE
}
export const ANSWER_CUT_OFF = 'This answer hit the length limit and stops early. Ask a narrower question for the rest.'
