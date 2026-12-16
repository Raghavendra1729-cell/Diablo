import type { ReactNode } from 'react'

interface Props {
  label: ReactNode
  how?: ReactNode
  value: ReactNode
  empty?: boolean
  tone?: 'ok' | 'danger'
  mono?: boolean
}

export function Metric({ label, how, value, empty, tone, mono }: Props) {
  const color = empty ? 'text-muted' : tone === 'ok' ? 'text-ok' : tone === 'danger' ? 'text-danger' : ''
  return (
    <div className="grid gap-x-6 gap-y-0.5 py-3 sm:grid-cols-[1fr_auto]">
      <dt className="text-sm font-semibold">{label}</dt>
      <dd className={`text-base tabular-nums sm:row-span-2 sm:text-right ${mono ? 'font-mono' : ''} ${color}`}>{value}</dd>
      {how && <dd className="max-w-[60ch] text-xs text-muted">{how}</dd>}
    </div>
  )
}
