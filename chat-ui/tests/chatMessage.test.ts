import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/client'
import { OFFLINE, UNREACHABLE } from '@/lib/chatErrors'
import type { ChatMessage } from '@/lib/chatMessage'
import type { ChatResult, StreamError, StreamEvent } from '@/api/types'
import { announcementFor, applyStreamEvent, failureOutcome, isTooLongAnswer, newTurn } from '@/lib/chatMessage'

const result: ChatResult = { response: 'Hi', kind: 'answer', ui: null, bookingConfirmed: false, bookingDetails: null, truncated: false, timing: { search: 90, firstToken: 900, total: 2100 }, tools: ['get_cp_profiles'], searchedRepos: 29 }
const details = { booking_id: 'b1', date: 'd', time: 't', email: 'e', meet_url: null }
const err = (
  code: StreamError['code'],
  retryable = true,
  retry_after: number | null = null,
  reason?: string,
): StreamEvent & { type: 'error' } => ({
  type: 'error',
  error: { code, message: 'boom', retryable, retry_after, reason },
})

describe('isTooLongAnswer', () => {
  it('returns the truncated flag', () => {
    expect(isTooLongAnswer({ ...result, truncated: true })).toBe(true)
    expect(isTooLongAnswer(result)).toBe(false)
  })
})

describe('applyStreamEvent', () => {
  it('stores the request id', () => {
    expect(applyStreamEvent({ type: 'meta', requestId: 'r1' }, '', 'q')).toEqual({ requestId: 'r1' })
  })

  it('appends token text to what was streamed', () => {
    expect(applyStreamEvent({ type: 'token', text: 'lo' }, 'hel', 'q')).toEqual({ content: 'hello' })
  })

  it('stores sources', () => {
    expect(applyStreamEvent({ type: 'sources', sources: [] }, '', 'q')).toEqual({ sources: [] })
  })

  it('done replaces the text and copies the kind and booking fields', () => {
    const patch = applyStreamEvent(
      { type: 'done', result: { ...result, bookingConfirmed: true, bookingDetails: details } },
      'draft',
      'q',
    )
    expect(patch).toEqual({
      content: 'Hi',
      kind: 'answer',
      state: 'done',
      ui: null,
      bookingConfirmed: true,
      bookingDetails: details,
      timing: { search: 90, firstToken: 900, total: 2100 },
      tools: ['get_cp_profiles'],
      searchedRepos: 29,
    })
  })

  it('done with a truncated answer keeps the text and says it was cut off', () => {
    const patch = applyStreamEvent({ type: 'done', result: { ...result, truncated: true } }, '', 'q')
    expect(patch.state).toBe('cutoff')
  })

  it('model busy shows the server message as a notice with retry', () => {
    const busy: StreamEvent = {
      type: 'error',
      error: { code: 'model_busy', message: 'The model is busy.', retryable: true, retry_after: 20 },
    }
    expect(applyStreamEvent(busy, '', 'q', 1000)).toEqual({
      content: 'The model is busy.',
      state: 'notice',
      retryText: 'q',
      limit: { reason: 'busy', until: 21_000 },
    })
  })

  it('error before any text shows the message, retryable keeps the text to resend', () => {
    expect(applyStreamEvent(err('internal'), '', 'q')).toEqual({ content: 'boom', state: 'error', retryText: 'q' })
  })

  it('non-retryable error has no retry text', () => {
    expect(applyStreamEvent(err('internal', false), '', 'q').retryText).toBeUndefined()
  })

  it('rate limit error becomes a notice with the wait', () => {
    expect(applyStreamEvent(err('rate_limited', true, 5), '', 'q')).toMatchObject({
      state: 'notice',
      content: 'Too many requests. Try again in 5 seconds.',
    })
  })

  it('keeps the question when the budget is used up, although the server says not to retry now', () => {
    expect(applyStreamEvent(err('rate_limited', false, 3600, 'budget_exceeded'), '', 'q', 0)).toMatchObject({
      retryText: 'q',
      limit: { reason: 'budget', until: 3_600_000 },
    })
  })

  it('error after text cuts off and keeps the content untouched', () => {
    const patch = applyStreamEvent(err('internal'), 'partial', 'q')
    expect(patch).toEqual({ state: 'cutoff', note: 'boom', retryText: 'q' })
  })
})

describe('failureOutcome', () => {
  const abort = new DOMException('stopped', 'AbortError')

  it('abort with text is stopped', () => {
    expect(failureOutcome(abort, 'some', 'q')).toEqual({ state: 'stopped', retryText: 'q' })
  })

  it('abort without text removes the reply', () => {
    expect(failureOutcome(abort, '', 'q')).toBeNull()
  })

  it('failure after text is cut off and retryable', () => {
    expect(failureOutcome(new TypeError('network'), 'some', 'q')).toEqual({ state: 'cutoff', retryText: 'q' })
  })

  it('failure before text is an error with the generic message', () => {
    expect(failureOutcome(new Error('odd'), '', 'q')).toMatchObject({
      state: 'error',
      content: 'Diablo could not complete that request. Your message was not lost.',
      retryText: 'q',
    })
  })

  it('a network failure says Diablo could not be reached, or that the visitor is offline', () => {
    expect(failureOutcome(new TypeError('network'), '', 'q')).toMatchObject({ state: 'error', content: UNREACHABLE })
    vi.stubGlobal('navigator', { onLine: false })
    expect(failureOutcome(new TypeError('network'), '', 'q')).toMatchObject({ state: 'error', content: OFFLINE })
    vi.unstubAllGlobals()
  })

  it('503 says the model is unavailable', () => {
    expect(failureOutcome(new ApiError('x', 503), '', 'q')?.content).toContain('model is unavailable')
  })

  it('429 is a notice using the reason', () => {
    const out = failureOutcome(new ApiError('x', 429, null, 'budget_exceeded'), '', 'q')
    expect(out?.state).toBe('notice')
    expect(out?.content).toContain('model budget')
    expect(out?.limit).toEqual({ reason: 'budget', until: null })
  })
})

describe('announcementFor', () => {
  const reply = (state: ChatMessage['state'], more: Partial<ChatMessage> = {}): ChatMessage => ({
    id: 2, role: 'assistant', content: 'text', createdAt: 0, state, ...more,
  })

  it('announces the stage while waiting', () => {
    expect(announcementFor(reply('streaming'), 'writing')).toBe('Writing the answer')
    expect(announcementFor(reply('streaming'), 'retrieving')).toBe('Searching his notes and repositories')
  })

  it('announces the outcome of the last reply', () => {
    expect(announcementFor(reply('done'), null)).toBe('Answer ready')
    expect(announcementFor(reply('error', { content: 'Broke.' }), null)).toBe('Broke.')
    expect(announcementFor(reply('notice', { content: 'Slow down.' }), null)).toBe('Slow down.')
    expect(announcementFor(reply('cutoff'), null)).toBe('The answer was cut off.')
    expect(announcementFor(reply('cutoff', { note: 'Dropped.' }), null)).toBe('Dropped.')
    expect(announcementFor(reply('stopped'), null)).toBe('Stopped.')
    expect(announcementFor(reply('streaming'), null)).toBe('')
    expect(announcementFor(undefined, null)).toBe('')
  })
})

describe('newTurn', () => {
  it('makes a user message and a streaming reply with the next id', () => {
    const [user, reply] = newTurn(3, 'hi', 5)
    expect(user).toMatchObject({ id: 3, role: 'user', content: 'hi', state: 'done' })
    expect(reply).toMatchObject({ id: 4, role: 'assistant', content: '', state: 'streaming' })
  })
})
