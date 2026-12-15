import { memo } from 'react'
import { RotateCcw } from 'lucide-react'
import type { Stage } from '@/api/types'
import { stageText, type ChatMessage } from '@/lib/chatMessage'
import { BookingForm } from '../widgets/BookingForm'
import { BookingReceipt } from '../widgets/BookingReceipt'
import { Markdown } from './Markdown'
import { MessageActions } from './MessageActions'
import { SourceList } from './SourceList'

interface Props {
  msg: ChatMessage
  stage: Stage | null
  disabled: boolean
  onSend: (text: string) => void
  onRetry: () => void
  onTrace: (requestId: string) => void
}

function RetryButton({ onRetry, disabled }: { onRetry: () => void; disabled: boolean }) {
  return (
    <button
      type="button"
      onClick={onRetry}
      disabled={disabled}
      className="inline-flex cursor-pointer items-center gap-1 rounded-control border border-current px-3 py-1 text-sm disabled:cursor-not-allowed disabled:opacity-40"
    >
      <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
      Retry
    </button>
  )
}

export const AssistantMessage = memo(function AssistantMessage({ msg, stage, disabled, onSend, onRetry, onTrace }: Props) {
  const { state } = msg
  const retry = msg.retryText ? <RetryButton onRetry={onRetry} disabled={disabled} /> : null

  if (state === 'notice' || state === 'error') {
    const colours = state === 'notice' ? 'bg-warn-bg text-warn' : 'bg-danger-bg text-danger'
    return (
      <div className={`flex flex-col items-start gap-3 rounded-box px-4 py-3 text-sm ${colours}`}>
        <p>{msg.content}</p>
        {retry}
      </div>
    )
  }

  const finished = state === 'done' || state === 'cutoff' || state === 'stopped'
  const booking = msg.ui?.type === 'booking' ? msg.ui : null

  return (
    <div className="flex flex-col gap-3">
      {state === 'streaming' && !msg.content ? (
        <p className="text-sm text-muted">{stageText(stage)}</p>
      ) : (
        <div className="answer max-w-[68ch] font-serif text-prose text-ink" data-streaming={state === 'streaming' ? '' : undefined}>
          <Markdown text={msg.content} />
        </div>
      )}
      {state === 'cutoff' && (
        <div className="flex flex-col items-start gap-2 text-xs text-muted">
          <p>{msg.note ?? 'The answer was cut off.'}</p>
          {retry}
        </div>
      )}
      {state === 'stopped' && <p className="text-xs text-muted">Stopped.</p>}
      {booking && <BookingForm date={booking.date} slots={booking.slots} onConfirm={onSend} disabled={disabled} />}
      {msg.ui?.type === 'calendar' && <BookingForm onConfirm={onSend} disabled={disabled} />}
      {msg.bookingConfirmed && msg.bookingDetails && <BookingReceipt details={msg.bookingDetails} />}
      {finished && <SourceList sources={msg.sources} searched={msg.searched} />}
      {finished && <MessageActions content={msg.content} requestId={msg.requestId} onTrace={onTrace} />}
    </div>
  )
})
