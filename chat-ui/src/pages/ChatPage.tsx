import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown } from 'lucide-react'
import { Composer, COMPOSER_ID } from '@/components/chat/Composer'
import { EmptyState } from '@/components/chat/EmptyState'
import { AssistantMessage } from '@/components/chat/AssistantMessage'
import { preloadMarkdown } from '@/components/chat/LazyMarkdown'
import { UserMessage } from '@/components/chat/UserMessage'
import { Sheet } from '@/components/Sheet'
import { usePanel } from '@/components/panel/PanelContext'
import { SidePanel } from '@/components/panel/SidePanel'
import { useChatStream } from '@/hooks/useChatStream'
import { useDocumentTitle } from '@/hooks/useDocumentTitle'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { useReadiness } from '@/hooks/useReadiness'
import { useStatusReport } from '@/hooks/useStatusReport'
import { announcementFor } from '@/lib/chatMessage'
import { suggestionsFor } from '@/lib/suggestions'
import { chatTitle } from '@/lib/titles'

const TraceDrawer = lazy(() => import('@/components/trace/TraceDrawer').then((m) => ({ default: m.TraceDrawer })))

const footerButton = 'min-h-8 cursor-pointer rounded-control px-2 text-xs text-muted hover:text-ink first:-ml-2'

export default function ChatPage() {
  const { messages, streaming, stage, send, retry, stop, reset } = useChatStream()
  const readiness = useReadiness()
  const status = useStatusReport()
  const { open: panelOpen, setOpen: setPanelOpen } = usePanel()
  const [traceId, setTraceId] = useState<string | null>(null)
  const [away, setAway] = useState(false)
  const scroller = useRef<HTMLElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)
  const lastTop = useRef(0)
  const closeTrace = useCallback(() => setTraceId(null), [])
  const empty = messages.length === 0
  // The side panel with the example questions shows from 1024px up; below that they go in the empty state.
  const wide = useMediaQuery('(min-width: 1024px)', true)

  useEffect(() => {
    const el = scroller.current
    if (el && pinned.current && messages.length > 0) el.scrollTop = el.scrollHeight
  }, [messages, stage])

  // Fetched while the visitor reads the first screen, so it is there before the first answer.
  useEffect(() => {
    const timer = setTimeout(preloadMarkdown, 1000)
    return () => clearTimeout(timer)
  }, [])

  // Content also grows without a new message (sources fading in, fonts loading).
  useEffect(() => {
    const el = scroller.current
    const inner = content.current
    if (!el || !inner || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => {
      if (pinned.current) el.scrollTop = el.scrollHeight
    })
    observer.observe(inner)
    return () => observer.disconnect()
  }, [empty])

  // Only a scroll up by the visitor unpins; growing content never does.
  const onScroll = () => {
    const el = scroller.current
    if (!el) return
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80
    if (atBottom) pinned.current = true
    else if (el.scrollTop < lastTop.current - 2) pinned.current = false
    lastTop.current = el.scrollTop
    setAway(!pinned.current)
  }

  const jumpToLatest = () => {
    const el = scroller.current
    if (!el) return
    pinned.current = true
    setAway(false)
    el.scrollTo({ top: el.scrollHeight, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  }

  const onSend = useCallback(
    (text: string) => {
      pinned.current = true
      setAway(false)
      void send(text)
    },
    [send],
  )

  const onRetry = useCallback(() => {
    pinned.current = true
    void retry()
  }, [retry])

  const newChat = () => {
    reset()
    setAway(false)
    document.getElementById(COMPOSER_ID)?.focus()
  }

  const asked = useMemo(() => messages.filter((m) => m.role === 'user').map((m) => m.content), [messages])
  const suggestions = useMemo(() => suggestionsFor({ booking: readiness.booking }), [readiness.booking])
  const nextQuestions = useMemo(
    () => suggestionsFor({ booking: readiness.booking, asked }).slice(0, 3),
    [readiness.booking, asked],
  )
  useDocumentTitle(chatTitle(asked[0]))

  const askFromPanel = (text: string) => {
    setPanelOpen(false)
    onSend(text)
  }
  const panel = (showHeading: boolean) => (
    <SidePanel
      showHeading={showHeading}
      suggestions={suggestions}
      onAsk={askFromPanel}
      askDisabled={streaming}
      voiceNumber={status.data?.features.voice_number}
    />
  )
  const lastIndex = messages.length - 1
  const announcement = announcementFor(messages[lastIndex], stage)

  return (
    <>
      <div className="flex min-h-0 w-full flex-1">
        <div className="relative flex min-w-0 flex-1 flex-col">
          <main ref={scroller} onScroll={onScroll} className="flex flex-1 flex-col overflow-y-auto overscroll-contain px-4 py-6 sm:px-6">
            <h1 className="sr-only">Chat with Diablo</h1>
            <div aria-live="polite" className="sr-only">
              {announcement}
            </div>
            {empty ? (
              <EmptyState suggestions={wide ? undefined : suggestions} onAsk={onSend} repos={status.data?.index.repos} />
            ) : (
              <div ref={content} className="mx-auto w-full max-w-[720px] space-y-7 pb-4">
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
                      latest={i === lastIndex}
                      nextQuestions={i === lastIndex ? nextQuestions : undefined}
                    />
                  ),
                )}
              </div>
            )}
          </main>
          {away && !empty && (
            <button
              type="button"
              onClick={jumpToLatest}
              className="absolute bottom-28 left-1/2 z-10 flex min-h-9 -translate-x-1/2 cursor-pointer items-center gap-1.5 rounded-full bg-ink px-3.5 text-xs font-medium text-paper shadow-sheet"
            >
              <ArrowDown className="size-3.5" aria-hidden="true" />
              Jump to latest
            </button>
          )}
          <Composer
            streaming={streaming}
            waking={readiness.state === 'starting'}
            unreachable={readiness.state === 'unreachable'}
            onSend={onSend}
            onStop={stop}
            actions={
              <>
                {!empty && (
                  <button type="button" onClick={newChat} className={footerButton}>
                    New chat
                  </button>
                )}
              </>
            }
          />
        </div>

        <aside aria-label="What Diablo can do" className="hidden lg:block lg:w-80 lg:shrink-0 lg:overflow-y-auto lg:border-l lg:border-line lg:bg-surface lg:p-5">
          {panel(true)}
        </aside>
      </div>

      {panelOpen && (
        <Sheet title="What I can do" onClose={() => setPanelOpen(false)}>
          {panel(false)}
        </Sheet>
      )}
      {traceId && (
        <Suspense>
          <TraceDrawer key={traceId} requestId={traceId} onClose={closeTrace} />
        </Suspense>
      )}
    </>
  )
}
