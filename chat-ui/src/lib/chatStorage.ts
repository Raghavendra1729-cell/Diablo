import type { ChatMessage } from '@/lib/chatMessage'

const KEY = 'diablo.chat'

function storage(): Storage | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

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
  const raw = storage()?.getItem(KEY)
  if (!raw) return []
  try {
    const parsed: unknown = JSON.parse(raw)
    return Array.isArray(parsed) && parsed.every(isMessage) ? settle(parsed) : []
  } catch {
    return []
  }
}

export function saveChat(messages: ChatMessage[]): void {
  const store = storage()
  if (!store) return
  try {
    if (messages.length === 0) store.removeItem(KEY)
    else store.setItem(KEY, JSON.stringify(messages))
  } catch {
    // Storage full or blocked: the chat still works, it just will not survive a reload.
  }
}
