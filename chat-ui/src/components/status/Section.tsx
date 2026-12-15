import type { ReactNode } from 'react'

interface Props {
  title: string
  children: ReactNode
}

export function Section({ title, children }: Props) {
  return (
    <section className="mt-12">
      <h2 className="text-lg font-semibold mb-3">{title}</h2>
      <dl className="border-y border-line divide-y divide-line">{children}</dl>
    </section>
  )
}
