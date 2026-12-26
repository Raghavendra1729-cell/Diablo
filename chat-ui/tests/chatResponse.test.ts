import { describe, expect, it } from 'vitest'
import { parseChatResponse, parseSources } from '@/lib/chatResponse'

describe('parseChatResponse', () => {
  it('accepts a strict booking interface response', () => {
    const result = parseChatResponse({
      response: 'Choose a time.',
      ui: { type: 'booking', date: '2026-09-01', slots: ['09:30', '14:00'] },
      booking_confirmed: false,
      booking_details: null,
    })
    expect(result.response).toBe('Choose a time.')
    expect(result.ui).toEqual({ type: 'booking', date: '2026-09-01', slots: ['09:30', '14:00'] })
  })

  it('reads the timing and the tools, and does without them from an older backend', () => {
    const base = { response: 'Hi', ui: null }
    expect(parseChatResponse({ ...base, latency_ms: { retrieve: 5, first_token: 900, total: 2100 }, tools: ['read_file', 3], searched_repos: 29 })).toMatchObject({
      timing: { search: 5, firstToken: 900, total: 2100 },
      tools: ['read_file'],
      searchedRepos: 29,
    })
    expect(parseChatResponse({ ...base, latency_ms: { retrieve: 0, first_token: null, total: 12 } }).timing).toEqual({ search: 0, firstToken: null, total: 12 })
    const split = { ...base, latency_ms: { retrieve: 300, search: 20, read_code: 270, first_token: 900, total: 2100 } }
    expect(parseChatResponse(split).timing?.search).toBe(20)
    expect(parseChatResponse(base)).toMatchObject({ timing: null, tools: [], searchedRepos: null })
  })

  it('rejects prose and malformed booking slots', () => {
    expect(() => parseChatResponse('Choose a time.')).toThrow(/invalid chat response/)
    expect(() =>
      parseChatResponse({ response: 'Choose a time.', ui: { type: 'booking', date: '2026-09-01', slots: ['9:30 AM'] } }),
    ).toThrow(/invalid booking availability/)
  })

  it('rejects an unknown ui type', () => {
    expect(() => parseChatResponse({ response: 'x', ui: { type: 'popup' } })).toThrow(/invalid interface action/)
  })

  it('requires complete details for confirmed bookings', () => {
    expect(() => parseChatResponse({ response: 'Booked.', booking_confirmed: true })).toThrow(/incomplete/)
    expect(() =>
      parseChatResponse({ response: 'Booked.', booking_confirmed: true, booking_details: { booking_id: 'a' } }),
    ).toThrow(/malformed/)
  })

  it('returns booking details when confirmed', () => {
    const result = parseChatResponse({
      response: 'Booked.',
      booking_confirmed: true,
      booking_details: { booking_id: 'a', date: '2026-09-01', time: '09:30', email: 'a@b.co', meet_url: 'https://meet.test/x' },
    })
    expect(result.bookingDetails?.meet_url).toBe('https://meet.test/x')
  })
})

describe('truncated flag', () => {
  it('reads truncated and defaults to false', () => {
    expect(parseChatResponse({ response: 'x', truncated: true }).truncated).toBe(true)
    expect(parseChatResponse({ response: 'x' }).truncated).toBe(false)
  })
})

describe('parseSources', () => {
  const ok = { repo: 'o/r', path: 'a.py', sha: 'abc', url: 'https://x.test/a', start_line: 1, end_line: 2, score: 0.4 }

  it('drops an item missing url and keeps the rest', () => {
    const noUrl = { ...ok, url: undefined }
    expect(parseSources([noUrl, ok])).toEqual([ok])
  })

  it('keeps kind and origin when valid and does not drop unknown ones', () => {
    expect(parseSources([{ ...ok, kind: 'repo_card', origin: 'own' }])).toEqual([{ ...ok, kind: 'repo_card', origin: 'own' }])
    const [odd] = parseSources([{ ...ok, kind: 'new_kind', origin: 7 }])
    expect(odd?.path).toBe('a.py')
    expect(odd?.kind).toBeUndefined()
    expect(odd?.origin).toBeUndefined()
  })

  it('defaults sha and score and ignores non-arrays', () => {
    const bare = { ...ok, sha: undefined, score: undefined }
    expect(parseSources([bare])).toEqual([{ ...ok, sha: '', score: 0 }])
    expect(parseSources('nope')).toEqual([])
  })
})

describe('reply kind', () => {
  it('reads kind from done and treats a missing or unknown one as an answer', () => {
    expect(parseChatResponse({ response: 'x', kind: 'private' }).kind).toBe('private')
    expect(parseChatResponse({ response: 'x', kind: 'not_covered' }).kind).toBe('not_covered')
    expect(parseChatResponse({ response: 'x', kind: 'off_topic' }).kind).toBe('off_topic')
    expect(parseChatResponse({ response: 'x' }).kind).toBe('answer')
    expect(parseChatResponse({ response: 'x', kind: 'nope' }).kind).toBe('answer')
  })
})
