import { describe, expect, it } from 'vitest'
import { buildChatHistory } from '@/lib/chatHistory'

describe('buildChatHistory', () => {
  it('keeps role and content', () => {
    const messages = [
      { role: 'user' as const, content: 'Earlier question' },
      { role: 'assistant' as const, content: 'Earlier answer' },
    ]
    expect(buildChatHistory(messages)).toEqual(messages)
  })

  it('omits errors and cut-off answers and adds the booking id', () => {
    expect(
      buildChatHistory([
        {
          role: 'assistant',
          content: 'Booked.',
          bookingDetails: { booking_id: 'abc', date: 'd', time: 't', email: 'e' },
        },
        { role: 'assistant', content: 'Timeout', state: 'error' },
        { role: 'assistant', content: 'Half an ans', state: 'cutoff' },
      ]),
    ).toEqual([{ role: 'assistant', content: 'Booked.\n[Booking ID: abc]' }])
  })

  it('omits stopped answers and the user turns that were never answered', () => {
    expect(
      buildChatHistory([
        { role: 'user', content: 'Q1', state: 'done' },
        { role: 'assistant', content: 'A1', state: 'done' },
        { role: 'user', content: 'Q2', state: 'unanswered' },
        { role: 'assistant', content: 'Half', state: 'stopped' },
      ]),
    ).toEqual([
      { role: 'user', content: 'Q1' },
      { role: 'assistant', content: 'A1' },
    ])
  })

  it('sends at most the last 20 messages', () => {
    const many = Array.from({ length: 25 }, (_, i) => ({ role: 'user' as const, content: String(i) }))
    const out = buildChatHistory(many)
    expect(out).toHaveLength(20)
    expect(out[0]?.content).toBe('5')
  })
})
