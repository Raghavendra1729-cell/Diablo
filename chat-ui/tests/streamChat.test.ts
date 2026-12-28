import { afterEach, describe, expect, it, vi } from 'vitest'
import { streamChat } from '@/api/chat'
import { ApiError, StreamStalled } from '@/api/client'
import { STALL_MS } from '@/api/stream'
import type { StreamEvent } from '@/api/types'
import { enc, frame, mockFetch, sseBody } from './helpers'


async function collect(signal?: AbortSignal) {
  const events: StreamEvent[] = []
  for await (const e of streamChat({ message: 'hi', history: [] }, signal)) events.push(e)
  return events
}

afterEach(() => vi.unstubAllGlobals())

const done = {
  response: 'Hello there',
  ui: null,
  booking_confirmed: false,
  booking_details: null,
  latency_ms: { retrieve: 1, first_token: 2, total: 3 },
}

describe('streamChat', () => {
  it('yields tokens in order and then the parsed done payload', async () => {
    mockFetch(
      sseBody([
        frame('meta', { request_id: 'req_1' }),
        frame('status', { stage: 'retrieving' }),
        frame('token', { text: 'Hel' }),
        frame('token', { text: 'lo' }),
        frame('sources', []),
        frame('done', done),
      ]),
    )
    const events = await collect()
    expect(events.map((e) => e.type)).toEqual(['meta', 'status', 'token', 'token', 'sources', 'done'])
    const text = events.flatMap((e) => (e.type === 'token' ? [e.text] : [])).join('')
    expect(text).toBe('Hello')
    const last = events.at(-1)
    expect(last?.type === 'done' && last.result.response).toBe('Hello there')
  })

  it('parses events split in the middle of a multi-byte character', async () => {
    const bytes = enc.encode(frame('token', { text: 'café' }))
    const cut = bytes.indexOf(0xc3) + 1
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, cut))
        c.enqueue(bytes.slice(cut))
        c.close()
      },
    })
    mockFetch(body)
    const events = await collect()
    expect(events).toEqual([{ type: 'token', text: 'café' }])
  })

  it('yields a final frame that has no blank line after it', async () => {
    mockFetch(sseBody([`event: token\ndata: ${JSON.stringify({ text: 'end' })}\n`]))
    expect(await collect()).toEqual([{ type: 'token', text: 'end' }])
  })

  it('decodes a multi-byte character cut off at the very end of the stream', async () => {
    const bytes = enc.encode('event: token\ndata: {"text":"é"}')
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, bytes.length - 3))
        c.enqueue(bytes.slice(bytes.length - 3))
        c.close()
      },
    })
    mockFetch(body)
    expect(await collect()).toEqual([{ type: 'token', text: 'é' }])
  })

  it('ignores unknown events', async () => {
    mockFetch(sseBody([frame('heartbeat', {}), frame('token', { text: 'a' })]))
    expect(await collect()).toEqual([{ type: 'token', text: 'a' }])
  })

  it('maps an error event', async () => {
    mockFetch(
      sseBody([
        frame('error', {
          code: 'rate_limited',
          message: 'slow',
          retryable: true,
          retry_after: 7,
          reason: 'user_rate_limit_exceeded',
        }),
      ]),
    )
    expect(await collect()).toEqual([
      {
        type: 'error',
        error: {
          code: 'rate_limited',
          message: 'slow',
          retryable: true,
          retry_after: 7,
          reason: 'user_rate_limit_exceeded',
        },
      },
    ])
  })

  it('drops a non-string reason on an error event', async () => {
    mockFetch(
      sseBody([frame('error', { code: 'rate_limited', message: 'slow', retryable: false, retry_after: null, reason: 42 })]),
    )
    const [event] = await collect()
    expect(event).toEqual({
      type: 'error',
      error: { code: 'rate_limited', message: 'slow', retryable: false, retry_after: null },
    })
    expect(event?.type === 'error' && 'reason' in event.error).toBe(false)
  })

  it('rejects an invalid done payload', async () => {
    mockFetch(sseBody([frame('done', { response: '' })]))
    await expect(collect()).rejects.toThrow(/invalid chat response/)
  })

  it('throws an ApiError with status and Retry-After for a 429 response', async () => {
    mockFetch(sseBody([]), { status: 429, headers: { 'Retry-After': '12' } })
    const err = await collect().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 429, retryAfter: 12 })
  })

  it('keeps a string reason from a 429 body', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ reason: 'user_rate_limit_exceeded' }), { status: 429 })),
    )
    const err = await collect().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 429, reason: 'user_rate_limit_exceeded' })
  })

  it('stops with an AbortError when the signal aborts mid-stream', async () => {
    mockFetch(sseBody([frame('token', { text: 'a' })], true))
    const controller = new AbortController()
    const seen: StreamEvent[] = []
    const run = (async () => {
      for await (const e of streamChat({ message: 'hi', history: [] }, controller.signal)) {
        seen.push(e)
        controller.abort()
      }
    })()
    await expect(run).rejects.toMatchObject({ name: 'AbortError' })
    expect(seen).toEqual([{ type: 'token', text: 'a' }])
  })

  it.each([
    ['goes quiet after the first event', () => mockFetch(sseBody([frame('status', { stage: 'retrieving' })], true))],
    ['never answers', () => vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))],
  ])('gives up on a connection that %s', async (_, connect) => {
    vi.useFakeTimers()
    try {
      connect()
      const outcome = expect(collect()).rejects.toBeInstanceOf(StreamStalled)
      await vi.advanceTimersByTimeAsync(STALL_MS)
      await outcome
    } finally {
      vi.useRealTimers()
    }
  })

  it('ignores the keep-alive comment lines', async () => {
    mockFetch(sseBody([': still working\n\n', frame('token', { text: 'a' })]))
    expect(await collect()).toEqual([{ type: 'token', text: 'a' }])
  })
})
