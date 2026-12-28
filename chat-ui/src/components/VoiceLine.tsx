export function VoiceLine({ number }: { number?: string | null }) {
  const dial = number?.replace(/[^\d+]/g, '') ?? ''
  if (!/\d/.test(dial)) return null
  return (
    <p className="text-sm text-muted">
      There is also a phone line, still experimental:{' '}
      <a href={`tel:${dial}`} className="text-accent underline underline-offset-2">
        {number}
      </a>
    </p>
  )
}
