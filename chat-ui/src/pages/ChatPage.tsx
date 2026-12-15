import { useCallback, useEffect, useRef, useState } from 'react'
import { Composer } from '@/components/chat/Composer'
import { EmptyState } from '@/components/chat/EmptyState'
import { AssistantMessage } from '@/components/chat/AssistantMessage'
import { UserMessage } from '@/components/chat/UserMessage'
import { Sheet } from '@/components/Sheet'
import { KnowledgePanel } from '@/components/panel/KnowledgePanel'
import { TraceDrawer } from '@/components/trace/TraceDrawer'
import { useChatStream } from '@/hooks/useChatStream'
import { useIndexStatus } from '@/hooks/useIndexStatus'
import { useReadiness } from '@/hooks/useReadiness'
import { useStatusReport } from '@/hooks/useStatusReport'
import { announcementFor } from '@/lib/chatMessage'

export default function ChatPage() {
  const { messages, streaming, stage, send, retry, stop, reset } = useChatStream()
  const index = useIndexStatus()
  const readiness = useReadiness()
  const status = useStatusReport()
  const [panelOpen, setPanelOpen] = useState(false)
  const [traceId, setTraceId] = useState<string | null>(null)
  const scroller = useRef<HTMLElement>(null)
  const pinned = useRef(true)
  const closeTrace = useCallback(() => setTraceId(null), [])

  useEffect(() => {
    const el = scroller.current
    if (el && pinned.current) el.scrollTop = el.scrollHeight
  }, [messages, stage])

  const onScroll = () => {
    const el = scroller.current
    if (el) pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120
  }

  const onSend = useCallback(
    (text: string) => {
      pinned.current = true
      void send(text)
    },
    [send],
  )

  const onRetry = useCallback(() => {
    pinned.current = true
    void retry()
  }, [retry])

  const voiceNumber = status.data?.features.voice_number
  const lastIndex = messages.length - 1
  const empty = messages.length === 0
  const announcement = announcementFor(messages[lastIndex], stage)

  return (
    <>
      <div className="flex-1 min-h-0 flex max-w-[1120px] w-full mx-auto">
        <div className="flex-1 min-w-0 flex flex-col">
          <main ref={scroller} onScroll={onScroll} className="flex-1 overflow-y-auto px-4 sm:px-6 py-4 flex flex-col">
            <h1 className="sr-only">Chat with Diablo</h1>
            <div aria-live="polite" className="sr-only">
              {announcement}
            </div>
            {empty ? (
              <EmptyState onSelect={onSend} voiceNumber={voiceNumber} />
            ) : (
              <div className="mx-auto w-full max-w-[720px] space-y-8 pb-4">
                {messages.map((msg, i) =>
                  msg.role === 'user' ? (
                    <UserMessage key={msg.id} text={msg.content} />
                  ) : (
                    <AssistantMessage
                      key={msg.id}
                      msg={msg}
                      stage={i === lastIndex ? stage : null}
                      disabled={i !== lastIndex || streaming}
                      onSend={onSend}
                      onRetry={onRetry}
                      onTrace={setTraceId}
                    />
                  ),
                )}
              </div>
            )}
          </main>
          <Composer
            streaming={streaming}
            waking={readiness === 'starting'}
            onSend={onSend}
            onStop={stop}
            actions={
              <>
                {!empty && (
                  <button
                    type="button"
                    onClick={reset}
                    className="text-xs text-muted hover:text-ink rounded-control cursor-pointer"
                  >
                    New chat
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setPanelOpen(true)}
                  className="text-xs text-muted hover:text-ink rounded-control cursor-pointer lg:hidden"
                >
                  What I know
                </button>
              </>
            }
          />
        </div>

        <aside className="hidden lg:block lg:w-72 lg:shrink-0 lg:overflow-y-auto lg:border-l lg:border-line lg:p-6">
          <KnowledgePanel data={index.data} unavailable={index.failed} voiceNumber={voiceNumber} />
        </aside>
      </div>

      {panelOpen && (
        <Sheet title="What I know" onClose={() => setPanelOpen(false)}>
          <KnowledgePanel data={index.data} unavailable={index.failed} voiceNumber={voiceNumber} showHeading={false} />
        </Sheet>
      )}
      {traceId && <TraceDrawer key={traceId} requestId={traceId} onClose={closeTrace} />}
    </>
  )
}
