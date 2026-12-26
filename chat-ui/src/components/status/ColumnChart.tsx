import { useState } from 'react'
import { More } from './Section'

export interface Column {
  // The full name, for the readout and the table: "26 Dec", "3 to 4 s".
  label: string
  // The short text under the axis; leave it out to skip this column.
  tick?: string
  value: number
}

interface Props {
  title: string
  // What one row of the table is: "Day", "Time to finish".
  heading: string
  columns: Column[]
  // Histogram ticks sit on the left edge of a column, day ticks in its middle.
  ticksAtEdge?: boolean
}

// One series, so one colour and no legend. The highest column carries its number; the rest show theirs on hover or tap, and in the table.
export function ColumnChart({ title, heading, columns, ticksAtEdge = false }: Props) {
  const [active, setActive] = useState<number | null>(null)
  const max = Math.max(...columns.map((c) => c.value))
  const peak = columns.findIndex((c) => c.value === max)
  const shown = columns[active ?? peak]
  if (!shown || max <= 0) return <p className="text-sm text-muted">{title}: nothing to draw yet.</p>
  return (
    <figure>
      <figcaption className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 text-sm">
        <span className="font-semibold text-ink">{title}</span>
        <span className="text-xs text-muted">
          {active === null && 'Most: '}
          {shown.label}, <span className="font-mono text-ink">{shown.value}</span>
        </span>
      </figcaption>
      <div role="img" aria-label={`${title}. Most: ${columns[peak]?.label}, ${max}. Every value is in the table below.`} onPointerLeave={() => setActive(null)}>
        <div className="flex h-36 border-b border-edge">
          {columns.map((c, i) => (
            <div key={c.label} onPointerEnter={() => setActive(i)} className="flex min-w-0 flex-1 flex-col items-center justify-end px-px">
              {i === peak && <span className="font-mono text-xs leading-5 text-ink">{c.value}</span>}
              {c.value > 0 && (
                <span
                  className={`min-h-0.5 w-full max-w-6 rounded-t-[4px] bg-accent ${active === null || active === i ? '' : 'opacity-45'}`}
                  style={{ height: `calc((100% - 1.25rem) * ${c.value / max})` }}
                />
              )}
            </div>
          ))}
        </div>
        <div className="flex h-5 pt-1 font-mono text-[0.6875rem] text-muted">
          {columns.map((c) => (
            <span key={c.label} className={`flex min-w-0 flex-1 whitespace-nowrap ${ticksAtEdge ? '' : 'justify-center'}`}>
              {c.tick && <span className={ticksAtEdge ? '-translate-x-1/2' : ''}>{c.tick}</span>}
            </span>
          ))}
        </div>
      </div>
      <div className="mt-2">
        <More label="As a table">
          <table className="text-sm">
            <thead>
              <tr className="text-left text-xs text-muted">
                <th className="pr-8 pb-1 font-medium">{heading}</th>
                <th className="pb-1 text-right font-medium">Answers</th>
              </tr>
            </thead>
            <tbody>
              {columns.map((c) => (
                <tr key={c.label}>
                  <td className="py-0.5 pr-8">{c.label}</td>
                  <td className="py-0.5 text-right font-mono tabular-nums">{c.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </More>
      </div>
    </figure>
  )
}
