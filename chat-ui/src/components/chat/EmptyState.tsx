import { VoiceLine } from '@/components/VoiceLine'

const SUGGESTIONS = [
  'What projects has Linga built?',
  "Which skills are on Linga's resume?",
  'Book a meeting with Linga',
]

interface Props {
  onSelect: (text: string) => void
  voiceNumber?: string | null
}

export function EmptyState({ onSelect, voiceNumber }: Props) {
  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-1 flex-col justify-center gap-4 py-8">
      <h2 className="font-serif text-xl text-ink">Ask about Linga's work</h2>
      <p className="text-base text-muted">
        Answers come from Linga's resume and GitHub repositories, with links to the lines used.
      </p>
      <ul className="flex flex-col items-start gap-3">
        {SUGGESTIONS.map((text) => (
          <li key={text}>
            <button
              type="button"
              onClick={() => onSelect(text)}
              className="cursor-pointer rounded-control border border-line bg-surface px-4 py-3 text-left text-base text-ink hover:border-accent"
            >
              {text}
            </button>
          </li>
        ))}
      </ul>
      <VoiceLine number={voiceNumber} />
    </div>
  )
}
