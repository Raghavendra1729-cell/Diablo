interface Props {
  label: string
  // 0 to 1, or null when it was not measured.
  share: number | null
  value: string
  note?: string
}

// A share of a whole. The numbers next to it say everything the bar does.
export function Meter({ label, share, value, note }: Props) {
  return (
    <li>
      <div className="flex items-baseline justify-between gap-4">
        <span className="text-sm font-semibold text-ink">{label}</span>
        <span className={`shrink-0 font-mono text-sm tabular-nums ${share === null ? 'text-muted' : 'text-ink'}`}>{value}</span>
      </div>
      <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-accent-wash" aria-hidden="true">
        {share !== null && share > 0 && <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(share, 1) * 100}%` }} />}
      </div>
      {note && <p className="mt-1.5 max-w-[76ch] text-pretty text-xs text-muted">{note}</p>}
    </li>
  )
}
