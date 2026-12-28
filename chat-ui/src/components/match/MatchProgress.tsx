import { Check } from 'lucide-react'
import type { MatchStage } from '@/api/match'

const STAGES: MatchStage[] = ['reading', 'searching', 'checking']

export const STAGE_TEXT: Record<MatchStage, string> = {
  reading: 'Reading the description',
  searching: 'Searching his repositories and notes',
  checking: 'Checking the sources',
}

export function MatchProgress({ stage, onCancel }: { stage: MatchStage; onCancel: () => void }) {
  const now = STAGES.indexOf(stage)
  return (
    <div>
      <div className="working-bar w-full" aria-hidden="true" />
      <div className="mt-5 flex items-start justify-between gap-4">
        <ol aria-label="Progress" className="space-y-2.5 text-sm">
          {STAGES.map((name, i) => (
            <li
              key={name}
              aria-current={i === now ? 'step' : undefined}
              className={`flex items-center gap-2.5 ${i === now ? 'font-medium text-ink' : 'text-muted'}`}
            >
              <span className="flex size-4 shrink-0 items-center justify-center" aria-hidden="true">
                {i < now ? (
                  <Check className="size-4 text-ok" />
                ) : (
                  <span className={`size-2 rounded-full ${i === now ? 'bg-accent' : 'border border-edge'}`} />
                )}
              </span>
              {STAGE_TEXT[name]}
            </li>
          ))}
        </ol>
        <button
          type="button"
          onClick={onCancel}
          className="min-h-9 shrink-0 cursor-pointer rounded-control border border-edge px-3 text-sm font-medium text-ink hover:border-accent"
        >
          Cancel
        </button>
      </div>
    </div>
  )
}
