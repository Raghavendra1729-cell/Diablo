import { ArrowUpRight, CalendarClock, FileText, FolderGit2, GitCommitHorizontal, Trophy, type LucideIcon } from 'lucide-react'
import type { Suggestion } from '@/lib/suggestions'
import { VoiceLine } from '@/components/VoiceLine'

interface Props {
  suggestions: Suggestion[]
  onAsk: (text: string) => void
  askDisabled?: boolean
  voiceNumber?: string | null
  showHeading?: boolean
}

const CAN_DO: { icon: LucideIcon; text: string }[] = [
  { icon: FileText, text: 'Answer questions about his resume, notes and projects.' },
  { icon: FolderGit2, text: 'Read his repositories and explain how a project works.' },
  { icon: Trophy, text: 'Look up his live coding ratings and recent submissions.' },
  { icon: GitCommitHorizontal, text: 'See what he pushed to GitHub lately.' },
  { icon: CalendarClock, text: 'Book a call with him.' },
]

export function SidePanel({ suggestions, onAsk, askDisabled = false, voiceNumber, showHeading = true }: Props) {
  return (
    <section aria-label="What I can do" className="space-y-5">
      {showHeading && <h2 className="text-lg font-bold tracking-[-0.02em] text-ink">What I can do</h2>}
      <ul className="space-y-2.5 text-sm text-muted">
        {CAN_DO.map(({ icon: Icon, text }) => (
          <li key={text} className="flex gap-2.5">
            <Icon className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden="true" />
            <span>{text}</span>
          </li>
        ))}
      </ul>
      <div className="space-y-2.5">
        <h3 className="text-sm font-semibold text-ink">Try one</h3>
        <ul className="flex flex-col gap-1.5">
          {suggestions.map((s) => (
            <li key={s.text}>
              <button
                type="button"
                disabled={askDisabled}
                onClick={() => onAsk(s.text)}
                className="group flex min-h-10 w-full cursor-pointer items-start justify-between gap-2 rounded-control border border-line bg-paper px-3 py-2 text-left text-sm font-medium text-ink transition-colors hover:border-accent hover:bg-accent-wash disabled:cursor-not-allowed disabled:opacity-50"
              >
                {s.text}
                <ArrowUpRight className="mt-0.5 size-3.5 shrink-0 text-edge group-hover:text-accent" aria-hidden="true" />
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
