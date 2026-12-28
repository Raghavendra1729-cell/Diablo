import { parseChatResponse, parseSources } from '@/lib/chatResponse'
import type { SseFrame } from '@/lib/sse'
import { frameData, postForEvents, toStreamError } from './stream'
import type { HistoryItem, StreamEvent } from './types'

// The server refuses a longer question (backend/src/schemas.py).
export const MAX_QUESTION_CHARS = 2000

function toStreamEvent(frame: SseFrame): StreamEvent | null {
  switch (frame.event) {
    case 'meta': {
      const { request_id } = frameData(frame)
      return typeof request_id === 'string' ? { type: 'meta', requestId: request_id } : null
    }
    case 'status': {
      const { stage } = frameData(frame)
      return stage === 'retrieving' || stage === 'writing' ? { type: 'status', stage } : null
    }
    case 'token': {
      const { text } = frameData(frame)
      return typeof text === 'string' ? { type: 'token', text } : null
    }
    case 'sources':
      return { type: 'sources', sources: parseSources(JSON.parse(frame.data)) }
    case 'done':
      return { type: 'done', result: parseChatResponse(JSON.parse(frame.data)) }
    case 'error':
      return { type: 'error', error: toStreamError(frame) }
    default:
      return null
  }
}

export async function* streamChat(
  req: { message: string; history: HistoryItem[] },
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  for await (const frame of postForEvents('/v1/chat/stream', req, signal)) {
    const event = toStreamEvent(frame)
    if (event) yield event
  }
}
