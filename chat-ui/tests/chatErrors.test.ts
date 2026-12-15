import { describe, expect, it } from 'vitest'
import { rateLimitMessage, streamErrorMessage } from '@/lib/chatErrors'

describe('rate limit message', () => {
  it('uses retry_after seconds', () => {
    expect(
      streamErrorMessage({ code: 'rate_limited', message: 'x', retryable: true, retry_after: 30 }),
    ).toBe('Too many requests. Try again in 30 seconds.')
  })

  it('rounds up and uses the singular', () => {
    expect(rateLimitMessage(1)).toBe('Too many requests. Try again in 1 second.')
    expect(rateLimitMessage(2.2)).toBe('Too many requests. Try again in 3 seconds.')
  })

  it('does not invent a number when retry_after is missing', () => {
    expect(rateLimitMessage(null)).not.toMatch(/\d/)
  })

  it('maps model_unavailable and keeps the server message for internal errors', () => {
    expect(streamErrorMessage({ code: 'model_unavailable', message: 'x', retryable: true, retry_after: null })).toMatch(
      /model is unavailable/,
    )
    expect(streamErrorMessage({ code: 'internal', message: 'boom', retryable: false, retry_after: null })).toBe('boom')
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
