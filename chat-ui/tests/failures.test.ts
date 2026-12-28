import { describe, expect, it } from 'vitest'
import { StreamFailed } from '@/api/client'
import { GENERIC_FAILURE, MODEL_UNAVAILABLE, reportedFailure, requestFailure } from '@/lib/failures'

describe('a failure that the server reported', () => {
  it('uses its words for a limit, and counts down to the end of it', () => {
    const error = { code: 'rate_limited' as const, message: 'Too many requests. Try again in 30 seconds.', retryable: true, retry_after: 30 }
    expect(reportedFailure(error, 0)).toEqual({ text: error.message, limit: { reason: 'shared', until: 30_000 } })
    expect(reportedFailure({ ...error, reason: 'budget_exceeded' }, 0).limit?.reason).toBe('budget')
  })

  it('has its own words for a model that is down, and for an error without a message', () => {
    const error = { code: 'model_unavailable' as const, message: 'x', retryable: true, retry_after: null }
    expect(reportedFailure(error)).toEqual({ text: MODEL_UNAVAILABLE })
    expect(reportedFailure({ ...error, code: 'internal', message: '' })).toEqual({ text: GENERIC_FAILURE })
    expect(reportedFailure({ ...error, code: 'internal', message: 'boom' })).toEqual({ text: 'boom' })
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
