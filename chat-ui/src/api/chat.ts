import { createSseParser, type SseFrame } from '@/lib/sse'
import { parseChatResponse, parseSources } from '@/lib/chatResponse'
import { StreamStalled, toApiError } from './client'
import type { HistoryItem, Stage, StreamError, StreamEvent } from './types'

type Obj = Record<string, unknown>

function asObject(data: unknown): Obj {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error('The server sent a malformed event.')
  }
  return data as Obj
}

function toStreamEvent(frame: SseFrame): StreamEvent | null {
  switch (frame.event) {
    case 'meta': {
      const { request_id } = asObject(JSON.parse(frame.data))
      return typeof request_id === 'string' ? { type: 'meta', requestId: request_id } : null
    }
    case 'status': {
      const { stage } = asObject(JSON.parse(frame.data))
      return stage === 'retrieving' || stage === 'writing'
        ? { type: 'status', stage: stage as Stage }
        : null
    }
    case 'token': {
      const { text } = asObject(JSON.parse(frame.data))
      return typeof text === 'string' ? { type: 'token', text } : null
    }
    case 'sources': {
      const list: unknown = JSON.parse(frame.data)
      return { type: 'sources', sources: parseSources(list) }
    }
    case 'done':
      return { type: 'done', result: parseChatResponse(JSON.parse(frame.data)) }
    case 'error': {
      const e = asObject(JSON.parse(frame.data))
      const code = e.code === 'rate_limited' || e.code === 'model_busy' || e.code === 'model_unavailable' ? e.code : 'internal'
      const error: StreamError = {
        code,
        message: typeof e.message === 'string' ? e.message : '',
        retryable: e.retryable === true,
        retry_after: typeof e.retry_after === 'number' ? e.retry_after : null,
        ...(typeof e.reason === 'string' ? { reason: e.reason } : {}),
      }
      return { type: 'error', error }
    }
    default:
      return null
  }
}

// The server sends a comment line every 10 seconds while it works, so 35 quiet seconds mean a dead connection.
export const STALL_MS = 35_000

function inTime<T>(work: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout>
  const stalled = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new StreamStalled()), STALL_MS)
  })
  return Promise.race([work, stalled]).finally(() => clearTimeout(timer))
}

export async function* streamChat(
  req: { message: string; history: HistoryItem[] },
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const res = await inTime(
    fetch('/v1/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(req),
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
      for (const frame of frames) {
        const event = toStreamEvent(frame)
        if (event) yield event
      }
      if (done) return
    }
  } finally {
    signal?.removeEventListener('abort', stop)
    stop()
  }
}
