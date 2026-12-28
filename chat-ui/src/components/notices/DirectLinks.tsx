import { ExternalLink } from '@/components/ExternalLink'
import { LINKS } from '@/lib/links'

// Shown when Diablo cannot answer, so the visitor still gets to his work and to him.
export function DirectLinks() {
  return (
    <p className="text-muted">
      Meanwhile, his work is on <ExternalLink href={LINKS.github}>GitHub</ExternalLink> and{' '}
      <ExternalLink href={LINKS.linkedin}>LinkedIn</ExternalLink>.
    </p>
  )
}
