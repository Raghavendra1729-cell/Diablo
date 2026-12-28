import { describe, expect, it } from 'vitest'
import { StreamFailed } from '@/api/client'
import { rateLimitMessage, reportedFailure, requestFailure } from '@/lib/failures'

describe('rate limit message', () => {
  it('uses retry_after seconds', () => {
    expect(reportedFailure({ code: 'rate_limited', message: 'x', retryable: true, retry_after: 30 }, 0)).toEqual({
      text: 'Too many requests. Try again in 30 seconds.',
      limit: { reason: 'shared', until: 30_000 },
    })
  })

  it('rounds up and uses the singular', () => {
    expect(rateLimitMessage(1)).toBe('Too many requests. Try again in 1 second.')
    expect(rateLimitMessage(2.2)).toBe('Too many requests. Try again in 3 seconds.')
  })

  it('does not invent a number when retry_after is missing', () => {
    expect(rateLimitMessage(null)).not.toMatch(/\d/)
  })

  it('maps model_unavailable and keeps the server message for internal errors', () => {
    const down = reportedFailure({ code: 'model_unavailable', message: 'x', retryable: true, retry_after: null })
    expect(down.text).toMatch(/model is unavailable/)
    expect(reportedFailure({ code: 'internal', message: 'boom', retryable: false, retry_after: null })).toEqual({ text: 'boom' })
  })
})

describe('gateway limit reasons', () => {
  it('says when to come back once the daily budget is spent', () => {
    expect(rateLimitMessage(43200, 'budget_exceeded')).toBe(
      'Diablo has used up its model budget for today. Try again in about 12 hours.',
    )
  })

  it('names the visitor when they are the one over the limit', () => {
    expect(rateLimitMessage(5, 'user_rate_limit_exceeded')).toBe('You are sending messages too fast. Try again in 5 seconds.')
  })

  it('speaks in minutes for long waits', () => {
    expect(rateLimitMessage(600, 'rate_limit_exceeded')).toBe('Too many requests. Try again in about 10 minutes.')
  })
})

describe('a request that failed', () => {
  it('uses what the server said in its error event', () => {
    const error = { code: 'internal' as const, message: 'This took too long.', retryable: true, retry_after: null }
    expect(requestFailure(new StreamFailed(error))).toEqual({ text: 'This took too long.' })
    const busy = { ...error, code: 'model_busy' as const, retry_after: 20 }
    expect(requestFailure(new StreamFailed(busy), 0).limit).toEqual({ reason: 'busy', until: 20_000 })
  })
})
