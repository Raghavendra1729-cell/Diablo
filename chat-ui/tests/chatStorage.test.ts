// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { loadChat, saveChat, settle } from '@/lib/chatStorage'
import type { ChatMessage } from '@/lib/chatMessage'

afterEach(() => sessionStorage.clear())

const user = (id: number, content = 'q'): ChatMessage => ({ id, role: 'user', content, createdAt: 0, state: 'done' })
const reply = (id: number, content: string, state: ChatMessage['state']): ChatMessage => ({ id, role: 'assistant', content, createdAt: 0, state })

describe('chatStorage', () => {
  it('round-trips a conversation and clears it when empty', () => {
    const chat = [user(1), reply(2, 'a', 'done')]
    saveChat(chat)
    expect(loadChat()).toEqual(chat)
    saveChat([])
    expect(sessionStorage.length).toBe(0)
    expect(loadChat()).toEqual([])
  })

  it('ignores storage it cannot read', () => {
    sessionStorage.setItem('diablo.chat', '{not json')
    expect(loadChat()).toEqual([])
    sessionStorage.setItem('diablo.chat', JSON.stringify([{ id: 'x' }]))
    expect(loadChat()).toEqual([])
  })

  it.each(['half', ''])('turns a reply cut short by a reload into a stopped one that can be asked again (%j)', (text) => {
    const chat = [user(1, 'first'), reply(2, 'a', 'done'), user(3, 'second'), reply(4, text, 'streaming')]
    expect(settle(chat)).toEqual([
      ...chat.slice(0, 2),
      { ...user(3, 'second'), state: 'unanswered' },
      { ...reply(4, text, 'stopped'), retryText: 'second' },
    ])
  })
})
