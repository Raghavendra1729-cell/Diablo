import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { ArrowUp, Square } from 'lucide-react'

export const COMPOSER_ID = 'composer-input'

interface Props {
  streaming: boolean
  waking?: boolean
  unreachable?: boolean
  onSend: (text: string) => void
  onStop: () => void
  actions?: ReactNode
}

export function Composer({ streaming, waking = false, unreachable = false, onSend, onStop, actions }: Props) {
  const [value, setValue] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)

  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [value])

  const submit = () => {
    if (!value.trim() || streaming) return
    onSend(value)
    setValue('')
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    } else if (e.key === 'Escape' && streaming) {
      e.preventDefault()
      onStop()
    }
  }

  const notice = unreachable
    ? 'Diablo cannot be reached right now. Questions will fail until the connection is back.'
    : waking
      ? 'Diablo is waking up. The first answer can take up to a minute.'
      : null

  return (
    <form
      className="shrink-0 px-4 pt-2 pb-[max(12px,env(safe-area-inset-bottom))] sm:px-6 sm:pb-4"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <div className="mx-auto max-w-[720px]">
        <div role="status">
          {notice && <p className="mb-2 rounded-r-control border-l-[3px] border-warn bg-warn-bg px-3 py-2 text-sm font-medium text-warn">{notice}</p>}
        </div>
        <div className="flex items-end gap-2 rounded-[18px] border border-edge bg-surface py-2 pr-2 pl-4 shadow-[0_1px_2px_rgb(0_0_0/0.04)] transition-shadow focus-within:border-accent focus-within:shadow-[0_0_0_3px_var(--color-accent-wash)]">
          <textarea
            id={COMPOSER_ID}
            ref={ref}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={onKeyDown}
            maxLength={2000}
            rows={1}
            enterKeyHint="send"
            placeholder="Ask about Linga's projects, skills or studies"
            aria-label="Message"
            aria-describedby="composer-hint"
            className="min-w-0 flex-1 resize-none bg-transparent py-2 text-base text-ink placeholder:text-muted focus:outline-none!"
          />
          {streaming ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop the answer"
              title="Stop (Esc)"
              className="flex size-10 shrink-0 cursor-pointer items-center justify-center rounded-full bg-ink text-paper hover:opacity-85"
            >
              <Square className="size-3 fill-current" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!value.trim()}
              aria-label="Send"
              className="flex size-10 shrink-0 cursor-pointer items-center justify-center rounded-full bg-accent text-accent-ink transition-transform active:scale-95 disabled:cursor-not-allowed disabled:bg-sunken disabled:text-edge"
            >
              <ArrowUp className="size-[18px]" strokeWidth={2.25} aria-hidden="true" />
            </button>
          )}
        </div>
        <div className="mt-1.5 flex min-h-8 items-center justify-between gap-4 text-xs text-muted">
          <div className="flex items-center gap-1 whitespace-nowrap">{actions}</div>
          <span id="composer-hint" className="hidden text-right sm:[@media(pointer:fine)]:inline">
            {streaming ? 'Esc to stop' : 'Enter to send, Shift+Enter for a new line'}
          </span>
        </div>
      </div>
    </form>
  )
}
