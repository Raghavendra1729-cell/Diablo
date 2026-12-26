const LINKS = [
  { label: 'GitHub', href: 'https://github.com/Raghavendra1729-cell' },
  { label: 'LinkedIn', href: 'https://linkedin.com/in/raghavendra-linga' },
]

// Shown when Diablo cannot answer, so the visitor still gets to his work and to him.
export function DirectLinks() {
  return (
    <p className="text-muted">
      Meanwhile, his work is on{' '}
      {LINKS.map(({ label, href }, i) => (
        <span key={label}>
          {i > 0 && ' and '}
          <a href={href} target="_blank" rel="noopener noreferrer" className="rounded-control text-accent underline underline-offset-2">
            {label}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        </span>
      ))}
      .
    </p>
  )
}
