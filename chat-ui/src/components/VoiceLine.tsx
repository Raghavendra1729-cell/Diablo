export function VoiceLine({ number }: { number?: string | null }) {
  const dial = number?.replace(/[^\d+]/g, '') ?? ''
  if (!/\d/.test(dial)) return null
  return (
    <p className="text-sm text-muted">
      Prefer to talk? Call{' '}
      <a href={`tel:${dial}`} className="text-accent hover:underline">
        {number}
      </a>{' '}
      and ask the same questions.
    </p>
  )
}
