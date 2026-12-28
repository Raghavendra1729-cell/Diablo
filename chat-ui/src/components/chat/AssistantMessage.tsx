import { memo, type ReactNode } from 'react'
import { Compass, Lock, SearchX, type LucideIcon } from 'lucide-react'
import type { ReplyKind, Stage } from '@/api/types'
import { isNonAnswer, stageText, type ChatMessage } from '@/lib/chatMessage'
import type { Suggestion } from '@/lib/suggestions'
import { BookingForm } from '../widgets/BookingForm'
import { BookingReceipt } from '../widgets/BookingReceipt'
import { ConfirmBooking } from '../widgets/ConfirmBooking'
import { AnswerFacts } from './AnswerFacts'
import { DirectLinks } from './DirectLinks'
import { LazyMarkdown } from './LazyMarkdown'
import { LimitNotice } from './LimitNotice'
import { MessageActions } from './MessageActions'
import { RetryButton } from './RetryButton'
import { SourceList } from './SourceList'

const NON_ANSWER: Record<Exclude<ReplyKind, 'answer'>, { label: string; icon: LucideIcon; note: string }> = {
  private: {
    label: 'Private',
    icon: Lock,
    note: 'A private matter, so it is not answered here and no sources are listed. Questions about his work, projects and studies are answered.',
  },
  not_covered: {
    label: 'Not covered',
    icon: SearchX,
    note: 'Diablo does not have this detail, so no sources are listed. Try naming a project, or ask him directly.',
  },
  off_topic: {
    label: 'Off topic',
    icon: Compass,
    note: 'Outside what this assistant answers, so no sources are listed. It answers questions about him and his work.',
  },
}

function NonAnswer({ kind, children }: { kind: Exclude<ReplyKind, 'answer'>; children: ReactNode }) {
  const { label, icon: Icon, note } = NON_ANSWER[kind]
  return (
    <div data-kind={kind} className="flex flex-col gap-3 rounded-box bg-sunken px-4 py-3.5">
      <p className="flex items-center gap-1.5 text-sm font-semibold text-ink">
        <Icon aria-hidden="true" className="size-4 text-muted" />
        {label}
      </p>
      <div className="answer font-serif text-prose text-ink">{children}</div>
      <p className="text-xs text-muted">{note}</p>
    </div>
  )
}

interface Props {
  msg: ChatMessage
  stage: Stage | null
  disabled: boolean
  onSend: (text: string) => void
  onRetry: () => void
  onTrace: (requestId: string) => void
  // Older replies keep their text but lose Retry; only the latest turn can be retried.
  latest?: boolean
  // Offered under a reply the notes could not back, on the latest reply only.
  nextQuestions?: Suggestion[]
}

function Waiting({ stage }: { stage: Stage | null }) {
  return (
    <div className="flex h-9 flex-col justify-center gap-2">
      <p className="text-sm font-medium text-ink">{stageText(stage)}</p>
      <span className="working-bar" aria-hidden="true" />
    </div>
  )
}

function EndNote({ children, action }: { children: string; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-dashed border-line pt-2 text-sm text-muted">
      <p>{children}</p>
      {action}
    </div>
  )
}

function NextQuestions({ title, items, onSend, disabled }: { title: string; items: Suggestion[]; onSend: (text: string) => void; disabled: boolean }) {
  if (items.length === 0) return null
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted">{title}</p>
      <ul className="flex flex-col items-start gap-1.5">
        {items.map((s) => (
          <li key={s.text}>
            <button
              type="button"
              disabled={disabled}
              onClick={() => onSend(s.text)}
              className="min-h-9 cursor-pointer rounded-control border border-line bg-surface px-3 py-1.5 text-left text-sm font-medium text-ink transition-colors hover:border-accent disabled:cursor-not-allowed disabled:opacity-50"
            >
              {s.text}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

export const AssistantMessage = memo(function AssistantMessage({ msg, stage, disabled, onSend, onRetry, onTrace, latest = true, nextQuestions }: Props) {
  const { state } = msg
  const canRetry = latest && Boolean(msg.retryText)

  if (state === 'notice' && msg.limit) {
    return <LimitNotice limit={msg.limit} canRetry={canRetry} disabled={disabled} onRetry={onRetry} />
  }

  if (state === 'notice' || state === 'error') {
    const colours = state === 'notice' ? 'border-warn bg-warn-bg text-warn' : 'border-danger bg-danger-bg text-danger'
    return (
      <div className={`flex animate-receipt-in flex-col items-start gap-3 rounded-r-box border-l-[3px] px-4 py-3 text-sm ${colours}`}>
        <p className="font-medium">{msg.content}</p>
        {canRetry && <RetryButton onRetry={onRetry} disabled={disabled} />}
        <DirectLinks />
      </div>
    )
  }

  if (state === 'stopped' && !msg.content) {
    return (
      <EndNote action={canRetry ? <RetryButton onRetry={onRetry} disabled={disabled} label="Ask again" /> : undefined}>
        Stopped before the answer began.
      </EndNote>
    )
  }

  const finished = state === 'done' || state === 'cutoff' || state === 'stopped'
  const booking = msg.ui?.type === 'booking' ? msg.ui : null
  const nonAnswer = isNonAnswer(msg)
  const plainAnswer = state === 'done' && !nonAnswer && !msg.ui && !msg.bookingConfirmed

  return (
    <article aria-label="Answer" className="flex animate-receipt-in flex-col gap-4">
      {state === 'streaming' && !msg.content ? (
        <Waiting stage={stage} />
      ) : nonAnswer ? (
        <NonAnswer kind={msg.kind as Exclude<ReplyKind, 'answer'>}>
          <LazyMarkdown text={msg.content} />
        </NonAnswer>
      ) : (
        <div className="answer max-w-[68ch] font-serif text-prose text-ink" data-streaming={state === 'streaming' ? '' : undefined}>
          <LazyMarkdown text={msg.content} />
        </div>
      )}
      {state === 'done' && msg.note && <EndNote>{msg.note}</EndNote>}
      {state === 'cutoff' && (
        <EndNote action={canRetry ? <RetryButton onRetry={onRetry} disabled={disabled} /> : undefined}>
          {msg.note ?? 'The answer was cut off here.'}
        </EndNote>
      )}
      {state === 'stopped' && (
        <EndNote action={canRetry ? <RetryButton onRetry={onRetry} disabled={disabled} label="Ask again" /> : undefined}>
          Stopped. The answer above is incomplete.
        </EndNote>
      )}
      {booking && <BookingForm date={booking.date} slots={booking.slots} onConfirm={onSend} disabled={disabled} />}
      {msg.ui?.type === 'calendar' && <BookingForm onConfirm={onSend} disabled={disabled} />}
      {msg.ui?.type === 'confirm' && latest && <ConfirmBooking onConfirm={onSend} disabled={disabled} />}
      {msg.bookingConfirmed && msg.bookingDetails && <BookingReceipt details={msg.bookingDetails} />}
      {nonAnswer && nextQuestions && <NextQuestions title="Try one of these instead:" items={nextQuestions} onSend={onSend} disabled={disabled} />}
      {finished && <SourceList sources={msg.sources} />}
      {finished && msg.timing && (
        <AnswerFacts timing={msg.timing} searchedRepos={msg.searchedRepos ?? null} sources={msg.sources?.length ?? 0} tools={msg.tools} />
      )}
      {finished && <MessageActions content={msg.content} requestId={msg.requestId} onTrace={onTrace} />}
      {plainAnswer && nextQuestions && (
        // From lg up the side panel already shows the example questions.
        <div className="lg:hidden">
          <NextQuestions title="Ask next:" items={nextQuestions.slice(0, 2)} onSend={onSend} disabled={disabled} />
        </div>
      )}
    </article>
  )
})
