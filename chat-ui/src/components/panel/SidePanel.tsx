import type { Suggestion } from '@/lib/suggestions'
import { VoiceLine } from '@/components/VoiceLine'

interface Props {
  suggestions: Suggestion[]
  onAsk: (text: string) => void
  askDisabled?: boolean
  voiceNumber?: string | null
  showHeading?: boolean
}

export function SidePanel({ suggestions, onAsk, askDisabled = false, voiceNumber, showHeading = true }: Props) {
  return (
    <section aria-label="What I can do" className="space-y-4">
      {showHeading && <h2 className="text-sm font-semibold text-ink">What I can do</h2>}
      <ul className="space-y-1.5 text-sm text-muted">
        <li>Answer questions about his resume, notes and projects.</li>
        <li>Read his repositories and explain how a project works.</li>
        <li>Look up his live coding ratings and recent submissions.</li>
        <li>See what he pushed to GitHub lately.</li>
        <li>Book a call with him.</li>
      </ul>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold text-ink">Try one</h3>
        <ul className="divide-y divide-line border-y border-line">
          {suggestions.map((s) => (
            <li key={s.text}>
              <button
                type="button"
                disabled={askDisabled}
                onClick={() => onAsk(s.text)}
                className="min-h-10 w-full cursor-pointer px-1 py-2 text-left text-sm text-ink hover:text-accent focus-visible:text-accent disabled:cursor-not-allowed disabled:opacity-50"
              >
                {s.text}
              </button>
            </li>
          ))}
        </ul>
      </div>
      <p className="text-xs text-muted">Numbers on how Diablo is doing are on the Status page.</p>
      <VoiceLine number={voiceNumber} />
    </section>
  )
}
