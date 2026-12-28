import type { ChatMessage } from '@/lib/chatMessage'
import { readTab, writeTab } from '@/lib/tabStorage'

const KEY = 'diablo.chat'

function isMessage(x: unknown): x is ChatMessage {
  if (x === null || typeof x !== 'object') return false
  const m = x as Record<string, unknown>
  return (
    typeof m.id === 'number' &&
    (m.role === 'user' || m.role === 'assistant') &&
    typeof m.content === 'string' &&
    typeof m.state === 'string'
  )
}

// A reply that was still streaming when the page went away cannot be resumed. It comes back as stopped, with
// whatever had arrived, so its question can be asked again.
export function settle(messages: ChatMessage[]): ChatMessage[] {
  return messages.map((m, i) => {
    if (m.state === 'streaming') return { ...m, state: 'stopped', retryText: messages[i - 1]?.content }
    return messages[i + 1]?.state === 'streaming' ? { ...m, state: 'unanswered' } : m
  })
}

export function loadChat(): ChatMessage[] {
  const saved = readTab(KEY)
  return Array.isArray(saved) && saved.every(isMessage) ? settle(saved) : []
}

export function saveChat(messages: ChatMessage[]): void {
  writeTab(KEY, messages.length > 0 ? messages : null)
}
