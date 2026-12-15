import { VoiceLine } from '@/components/VoiceLine'
import type { Suggestion } from '@/lib/suggestions'

interface Props {
  suggestions: Suggestion[]
  onSelect: (text: string) => void
  voiceNumber?: string | null
}

export function EmptyState({ suggestions, onSelect, voiceNumber }: Props) {
  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-1 flex-col justify-center gap-6 py-8 sm:py-12">
      <div className="flex flex-col gap-3">
        <h2 className="font-serif text-xl text-ink">Ask about Linga's work</h2>
        <p className="max-w-[60ch] text-base text-muted">
          Diablo answers from his resume, his own notes and his GitHub repositories. Each answer lists the files it
          used, and it says so when they do not cover a question.
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold text-ink">Questions to start with</h3>
        <ul className="flex flex-col border-y border-line divide-y divide-line">
          {suggestions.map((s) => (
            <li key={s.text}>
              <button
                type="button"
                onClick={() => onSelect(s.text)}
                className="group flex min-h-12 w-full cursor-pointer items-baseline justify-between gap-4 px-1 py-3 text-left hover:bg-surface focus-visible:bg-surface"
              >
                <span className="text-base text-ink group-hover:text-accent">{s.text}</span>
                <span className="shrink-0 text-xs text-muted">{s.from}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <VoiceLine number={voiceNumber} />
    </div>
  )
}
