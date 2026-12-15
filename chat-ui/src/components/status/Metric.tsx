import type { ReactNode } from 'react'

interface Props {
  label: string
  how: string
  value: ReactNode
  empty?: boolean
  tone?: 'ok' | 'danger'
  mono?: boolean
}

export function Metric({ label, how, value, empty, tone, mono }: Props) {
  const color = empty ? 'text-muted' : tone === 'ok' ? 'text-ok' : tone === 'danger' ? 'text-danger' : ''
  return (
    <div className="grid grid-cols-[1fr_auto] gap-x-4 py-3">
      <dt className="text-sm font-semibold">{label}</dt>
      <dd className={`row-span-2 text-base tabular-nums text-right ${mono ? 'font-mono' : ''} ${color}`}>{value}</dd>
      <dd className="text-xs text-muted">{how}</dd>
    </div>
  )
}
