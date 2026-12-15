import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { ArrowUp, Square } from 'lucide-react'

interface Props {
  streaming: boolean
  waking?: boolean
  onSend: (text: string) => void
  onStop: () => void
  actions?: ReactNode
}

export function Composer({ streaming, waking = false, onSend, onStop, actions }: Props) {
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
    }
  }

  return (
    <form
      className="shrink-0 px-4 sm:px-6 pt-2 pb-[max(16px,env(safe-area-inset-bottom))]"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <div className="max-w-[720px] mx-auto">
        <div role="status">
          {waking && (
            <p className="mb-2 bg-warn-bg text-warn text-sm rounded-box px-3 py-2">
              Diablo is waking up. The first answer can take up to a minute.
            </p>
          )}
        </div>
        <div className="flex items-end gap-2 bg-surface border border-line rounded-box px-3 py-2 focus-within:border-accent focus-within:shadow-[0_0_0_1px_var(--color-accent)]">
          <textarea
            ref={ref}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={onKeyDown}
            maxLength={2000}
            rows={1}
            placeholder="Ask about Linga's projects, skills or experience"
            aria-label="Message"
            className="flex-1 min-w-0 bg-transparent resize-none py-1 text-base text-ink placeholder:text-muted focus:outline-none!"
          />
          {streaming ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop"
              className="size-8 shrink-0 rounded-control bg-surface border border-line text-ink flex items-center justify-center cursor-pointer"
            >
              <Square className="size-3 fill-current" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!value.trim()}
              aria-label="Send"
              className="size-8 shrink-0 rounded-control bg-accent text-accent-ink flex items-center justify-center cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <ArrowUp className="size-4" aria-hidden="true" />
            </button>
          )}
        </div>
        <div className="mt-2 flex items-center justify-between gap-4 text-xs text-muted">
          <div className="flex items-center gap-4">{actions}</div>
          <span className="hidden [@media(hover:hover)]:inline">
            Enter to send, Shift+Enter for a new line
          </span>
        </div>
      </div>
    </form>
  )
}
