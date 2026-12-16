interface Props {
  onOpenPanel?: () => void
}

export function EmptyState({ onOpenPanel }: Props) {
  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-1 flex-col justify-center gap-4 py-8 sm:py-12">
      <h2 className="font-serif text-xl text-ink">Ask about Linga's work</h2>
      <p className="max-w-[60ch] text-base text-muted">
        Diablo answers from his resume, his own notes and his GitHub repositories. It also checks his coding profiles
        and latest pushes when you ask about them. Each answer lists the files it used, and it says so when they do not
        cover a question.
      </p>
      {onOpenPanel && (
        <button
          type="button"
          onClick={onOpenPanel}
          className="min-h-10 w-fit cursor-pointer rounded-control border border-line bg-surface px-3 text-sm text-ink hover:border-accent lg:hidden"
        >
          See what I can do and example questions
        </button>
      )}
    </div>
  )
}
