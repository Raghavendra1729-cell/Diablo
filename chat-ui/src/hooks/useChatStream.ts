import { useCallback, useEffect, useRef, useState } from 'react'
import { streamChat } from '@/api/chat'
import type { Stage } from '@/api/types'
import { buildChatHistory } from '@/lib/chatHistory'
import { applyStreamEvent, failureOutcome, newTurn, type ChatMessage } from '@/lib/chatMessage'
import { loadChat, saveChat } from '@/lib/chatStorage'

// messagesRef mirrors the messages state so send and retry can read the latest
// list synchronously. Reading state there would give a stale list, because
// several updates can happen before React re-renders.
export function useChatStream() {
  const [messages, setMessages] = useState<ChatMessage[]>(loadChat)
  const [streaming, setStreaming] = useState(false)
  const [stage, setStage] = useState<Stage | null>(null)

  const messagesRef = useRef<ChatMessage[]>(messages)
  const streamingRef = useRef(false)
  const controllerRef = useRef<AbortController | null>(null)
  const session = useRef(0)
  const nextId = useRef(messages.reduce((max, m) => Math.max(max, m.id + 1), 1))

  const update = useCallback((next: (prev: ChatMessage[]) => ChatMessage[]) => {
    messagesRef.current = next(messagesRef.current)
    setMessages(messagesRef.current)
  }, [])

  const patch = useCallback(
    (id: number, changes: Partial<ChatMessage>) =>
      update((prev) => prev.map((m) => (m.id === id ? { ...m, ...changes } : m))),
    [update],
  )

  useEffect(() => () => controllerRef.current?.abort(), [])

  useEffect(() => saveChat(messages), [messages])

  const send = useCallback(
    async (input: string) => {
      const message = input.trim()
      if (!message || streamingRef.current) return
      const history = buildChatHistory(messagesRef.current)
      const mySession = session.current
      const controller = new AbortController()
      controllerRef.current = controller
      streamingRef.current = true
      setStreaming(true)
      setStage(null)
      const userId = nextId.current
      const replyId = userId + 1
      update((prev) => [...prev, ...newTurn(userId, message, Date.now())])
      nextId.current += 2
      let streamed = ''
      let finished = false
      let answered = false
      const alive = () => session.current === mySession
      try {
        for await (const event of streamChat({ message, history }, controller.signal)) {
          if (!alive()) return
          if (event.type === 'status') {
            setStage(event.stage)
            if (event.stage === 'retrieving') patch(replyId, { searched: true })
            continue
          }
          const change = applyStreamEvent(event, streamed, message)
          patch(replyId, change)
          if (event.type === 'token') streamed += event.text
          finished ||= event.type === 'done' || event.type === 'error'
          answered ||= change.state === 'done'
        }
        if (!finished && alive()) throw new Error('The stream ended early.')
      } catch (err) {
        if (!alive()) return
        const outcome = failureOutcome(err, streamed, message)
        if (outcome) patch(replyId, outcome)
        else update((prev) => prev.filter((m) => m.id !== replyId))
      } finally {
        if (!answered && alive()) patch(userId, { state: 'unanswered' })
        if (controllerRef.current === controller) {
          controllerRef.current = null
          streamingRef.current = false
          setStreaming(false)
          setStage(null)
        }
      }
    },
    [update, patch],
  )

  const retry = useCallback(() => {
    const [failedUser, failedReply] = messagesRef.current.slice(-2)
    if (!failedUser || !failedReply?.retryText || streamingRef.current) return
    update((prev) => prev.slice(0, -2))
    void send(failedReply.retryText)
  }, [update, send])

  const stop = useCallback(() => controllerRef.current?.abort(), [])

  const reset = useCallback(() => {
    session.current += 1
    controllerRef.current?.abort()
    controllerRef.current = null
    streamingRef.current = false
    messagesRef.current = []
    setMessages([])
    setStreaming(false)
    setStage(null)
  }, [])

  return { messages, streaming, stage, send, retry, stop, reset }
}
