import type { ReactNode } from 'react'

interface Props {
  title: string
  note?: string
  children: ReactNode
}

export function Section({ title, note, children }: Props) {
  return (
    <section className="mt-10">
      <h2 className={`text-lg font-semibold ${note ? 'mb-1' : 'mb-3'}`}>{title}</h2>
      {note && <p className="mb-3 max-w-[60ch] text-xs text-muted">{note}</p>}
      <dl className="border-y border-line divide-y divide-line">{children}</dl>
    </section>
  )
}
