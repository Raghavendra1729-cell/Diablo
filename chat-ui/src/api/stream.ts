import { createSseParser, type SseFrame } from '@/lib/sse'
import { StreamStalled, toApiError } from './client'
import type { StreamError } from './types'

// The server sends a comment line every 10 seconds while it works, so 35 quiet seconds mean a dead connection.
export const STALL_MS = 35_000

function inTime<T>(work: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout>
  const stalled = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new StreamStalled()), STALL_MS)
  })
  return Promise.race([work, stalled]).finally(() => clearTimeout(timer))
}

export function frameData(frame: SseFrame): Record<string, unknown> {
  const data: unknown = JSON.parse(frame.data)
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error('The server sent a malformed event.')
  }
  return data as Record<string, unknown>
}

export function toStreamError(frame: SseFrame): StreamError {
  const e = frameData(frame)
  return {
    code: e.code === 'rate_limited' || e.code === 'model_busy' || e.code === 'model_unavailable' ? e.code : 'internal',
    message: typeof e.message === 'string' ? e.message : '',
    retryable: e.retryable === true,
    retry_after: typeof e.retry_after === 'number' ? e.retry_after : null,
    ...(typeof e.reason === 'string' ? { reason: e.reason } : {}),
  }
}

// Sends the request and gives the events of the answer one by one.
export async function* postForEvents(path: string, body: object, signal?: AbortSignal): AsyncGenerator<SseFrame> {
  const res = await inTime(
    fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      signal,
    }),
  )
  if (!res.ok) throw await toApiError(res)
  if (!res.body) throw new Error('The server sent no response body.')

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  const parser = createSseParser()
  const stop = () => void reader.cancel().catch(() => {})
  signal?.addEventListener('abort', stop)
  try {
    for (;;) {
      const { done, value } = await inTime(reader.read())
      if (signal?.aborted) throw new DOMException('The request was aborted.', 'AbortError')
      const frames = done
        ? [...parser.push(decoder.decode()), ...parser.flush()]
        : parser.push(decoder.decode(value, { stream: true }))
      yield* frames
      if (done) return
    }
  } finally {
    signal?.removeEventListener('abort', stop)
    stop()
  }
}
