import type { ReactNode } from 'react'

interface Props {
  title: string
  // One sentence that says the result, for a reader who stops here.
  lead: ReactNode
  children?: ReactNode
}

export function Section({ title, lead, children }: Props) {
  return (
    <section className="grid gap-x-10 gap-y-4 border-t border-line py-8 lg:grid-cols-[11rem_minmax(0,1fr)]">
      <h2 className="text-base font-semibold text-ink">{title}</h2>
      <div className="min-w-0 space-y-6">
        <p className="max-w-[52ch] text-lg font-medium tracking-[-0.015em] text-pretty text-ink">{lead}</p>
        {children}
      </div>
    </section>
  )
}

export function Rows({ children }: { children: ReactNode }) {
  return <dl className="divide-y divide-line border-y border-line">{children}</dl>
}

// The second level, for a reader who wants every number and how it is measured.
export function More({ label, children }: { label: string; children: ReactNode }) {
  return (
    <details>
      <summary className="w-fit cursor-pointer rounded-control py-1 text-sm font-medium text-accent hover:underline">{label}</summary>
      <div className="mt-3">{children}</div>
    </details>
  )
}
