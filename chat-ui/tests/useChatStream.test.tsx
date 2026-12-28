// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { buildChatHistory } from '@/lib/chatHistory'
import { useChatStream } from '@/hooks/useChatStream'
import { ANSWER_CUT_OFF } from '@/lib/failures'
import { frame, mockFetch, sseBody } from './helpers'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

const doneData = { response: 'Final answer', ui: null, booking_confirmed: false, booking_details: null }

describe('useChatStream', () => {
  it('replaces streamed text with done.response and stores sources and request id', async () => {
    mockFetch(
      sseBody([
        frame('meta', { request_id: 'req_1' }),
        frame('token', { text: 'draft' }),
        frame('sources', []),
        frame('done', doneData),
      ]),
    )
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    const reply = result.current.messages[1]
    expect(reply).toMatchObject({ content: 'Final answer', state: 'done', requestId: 'req_1', sources: [] })
    expect(result.current.streaming).toBe(false)
  })

  it('keeps partial text and marks it cut off when the stream drops', async () => {
    let sent = false
    const body = new ReadableStream<Uint8Array>({
      pull(c) {
        if (sent) c.error(new TypeError('network'))
        else c.enqueue(new TextEncoder().encode(frame('token', { text: 'partial' })))
        sent = true
      },
    })
    mockFetch(body)
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    expect(result.current.messages[1]).toMatchObject({ content: 'partial', state: 'cutoff', retryText: 'hello' })
  })

  it('shows the rate limit message from retry_after', async () => {
    mockFetch(sseBody([frame('error', { code: 'rate_limited', message: 'x', retryable: true, retry_after: 12 })]))
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    expect(result.current.messages[1]).toMatchObject({
      content: 'Too many requests. Try again in 12 seconds.',
      state: 'notice',
    })
  })

  it('shows the budget exceeded message from a rate_limited error event reason', async () => {
    mockFetch(
      sseBody([
        frame('error', {
          code: 'rate_limited',
          reason: 'budget_exceeded',
          retryable: false,
          retry_after: null,
        }),
      ]),
    )
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    expect(result.current.messages[1]?.content).toContain('Diablo has used up its model budget for today.')
    expect(result.current.messages[1]).toMatchObject({
      state: 'notice',
      retryText: 'hello',
    })
  })

  it('uses the reason from an HTTP 429 body', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ reason: 'user_rate_limit_exceeded' }), { status: 429 })),
    )
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    expect(result.current.messages[1]?.content).toContain('You are sending messages too fast.')
  })

  it('sends a turn that hit the length limit with the next question, so "and the second one?" has a context', async () => {
    mockFetch(sseBody([frame('done', { ...doneData, truncated: true })]))
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    expect(result.current.messages[1]?.note).toBe(ANSWER_CUT_OFF)
    expect(buildChatHistory(result.current.messages)).toEqual([
      { role: 'user', content: 'hello' },
      { role: 'assistant', content: 'Final answer' },
    ])
  })

  it('stop keeps the text received so far', async () => {
    mockFetch(sseBody([frame('token', { text: 'so far' })], true))
    const { result } = renderHook(() => useChatStream())
    let pending: Promise<void> = Promise.resolve()
    act(() => {
      pending = result.current.send('hello')
    })
    await waitFor(() => expect(result.current.messages[1]?.content).toBe('so far'))
    await act(async () => {
      result.current.stop()
      await pending
    })
    expect(result.current.messages[1]).toMatchObject({ content: 'so far', state: 'stopped' })
    expect(result.current.messages[0]).toMatchObject({ state: 'unanswered' })
    expect(buildChatHistory(result.current.messages)).toEqual([])
    expect(result.current.streaming).toBe(false)
  })

  it('stop before the first word keeps the question, which can be asked again', async () => {
    mockFetch(sseBody([], true))
    const { result } = renderHook(() => useChatStream())
    let pending: Promise<void> = Promise.resolve()
    act(() => {
      pending = result.current.send('hello')
    })
    await waitFor(() => expect(result.current.messages).toHaveLength(2))
    await act(async () => {
      result.current.stop()
      await pending
    })
    expect(result.current.messages).toMatchObject([
      { role: 'user', state: 'unanswered' },
      { role: 'assistant', content: '', state: 'stopped', retryText: 'hello' },
    ])
    expect(buildChatHistory(result.current.messages)).toEqual([])
  })

  it('retry replaces the failed turn instead of adding a second user message', async () => {
    mockFetch(sseBody([frame('error', { code: 'internal', message: 'x', retryable: true, retry_after: null })]))
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    expect(result.current.messages[1]).toMatchObject({ state: 'error', retryText: 'hello' })

    const fetchMock = vi.fn(async () => new Response(sseBody([frame('done', doneData)])))
    vi.stubGlobal('fetch', fetchMock)
    await act(() => result.current.retry())
    expect(result.current.messages.map((m) => [m.role, m.state])).toEqual([
      ['user', 'done'],
      ['assistant', 'done'],
    ])
    const sent = JSON.parse(String((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body)) as {
      history: unknown[]
    }
    expect(sent.history).toEqual([])
  })

  it('an error event after tokens keeps the partial text, marks it cut off and shows the message', async () => {
    mockFetch(
      sseBody([
        frame('token', { text: 'partial' }),
        frame('error', { code: 'model_unavailable', message: 'x', retryable: true, retry_after: null }),
      ]),
    )
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    expect(result.current.messages[1]).toMatchObject({
      content: 'partial',
      state: 'cutoff',
      note: 'The model is unavailable right now. Please try again.',
      retryText: 'hello',
    })
    expect(buildChatHistory(result.current.messages)).toEqual([])
  })

  it('reset clears the conversation', async () => {
    mockFetch(sseBody([frame('done', doneData)]))
    const { result } = renderHook(() => useChatStream())
    await act(() => result.current.send('hello'))
    act(() => result.current.reset())
    expect(result.current.messages).toEqual([])
  })

  it('reset during a stream ignores the old stream', async () => {
    mockFetch(sseBody([frame('token', { text: 'old' })], true))
    const { result } = renderHook(() => useChatStream())
    let pending: Promise<void> = Promise.resolve()
    act(() => {
      pending = result.current.send('hello')
    })
    await waitFor(() => expect(result.current.messages[1]?.content).toBe('old'))
    act(() => result.current.reset())
    await act(() => pending)
    expect(result.current.messages).toEqual([])
    expect(result.current.streaming).toBe(false)
  })

  it('keeps the conversation across a remount in the same tab, and New chat clears it', async () => {
    mockFetch(sseBody([frame('token', { text: 'Final answer' }), frame('sources', []), frame('done', doneData)]))
    const first = renderHook(() => useChatStream())
    await act(() => first.result.current.send('hello'))
    first.unmount()

    const second = renderHook(() => useChatStream())
    expect(second.result.current.messages.map((m) => m.content)).toEqual(['hello', 'Final answer'])
    act(() => second.result.current.reset())
    second.unmount()

    expect(renderHook(() => useChatStream()).result.current.messages).toEqual([])
  })

  it('gives new messages ids after the restored ones', async () => {
    mockFetch(sseBody([frame('done', doneData)]))
    const first = renderHook(() => useChatStream())
    await act(() => first.result.current.send('one'))
    first.unmount()
    mockFetch(sseBody([frame('done', doneData)]))
    const second = renderHook(() => useChatStream())
    await act(() => second.result.current.send('two'))
    const ids = second.result.current.messages.map((m) => m.id)
    expect(new Set(ids).size).toBe(ids.length)
  })
})
