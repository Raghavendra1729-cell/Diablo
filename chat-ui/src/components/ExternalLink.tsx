import type { ReactNode } from 'react'

export function ExternalLink({ href, className = '', children }: { href: string; className?: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={`rounded-control underline underline-offset-2 ${className || 'text-accent'}`}>
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  )
}
