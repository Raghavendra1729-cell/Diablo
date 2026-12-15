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

// A reply that was still streaming when the page went away cannot be resumed.
// Keep what arrived as a stopped answer, or drop an empty one and mark its question unanswered.
export function settle(messages: ChatMessage[]): ChatMessage[] {
  const out: ChatMessage[] = []
  for (const m of messages) {
    if (m.state !== 'streaming') {
      out.push(m)
      continue
    }
    if (m.content) {
      out.push({ ...m, state: 'stopped' })
      continue
    }
    const prev = out[out.length - 1]
    if (prev?.role === 'user') out[out.length - 1] = { ...prev, state: 'unanswered' }
  }
  return out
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
