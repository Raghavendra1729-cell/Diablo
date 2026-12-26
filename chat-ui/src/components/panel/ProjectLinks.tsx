import { Link } from 'react-router'
import { ExternalLink } from '@/components/ExternalLink'
import { LIMITS_NOTE } from '@/lib/limits'
import { LINKS } from '@/lib/links'

const quiet = 'text-ink decoration-line hover:text-accent'

export function ProjectLinks() {
  return (
    <div className="space-y-2.5 border-t border-line pt-5 text-sm text-muted">
      <h3 className="font-semibold text-ink">Behind this page</h3>
      <p>
        Diablo finds the sources, then asks a hosted model through his <ExternalLink href={LINKS.gatewayLive} className={quiet}>LLM gateway</ExternalLink>. {LIMITS_NOTE}
      </p>
      <p>
        <Link to="/status" className="rounded-control font-medium text-accent underline underline-offset-2">
          Metrics and how it fits together
        </Link>
      </p>
      <ul className="flex flex-wrap gap-x-4 gap-y-1.5">
        <li><ExternalLink href={LINKS.diabloCode} className={quiet}>Diablo code</ExternalLink></li>
        <li><ExternalLink href={LINKS.gatewayCode} className={quiet}>Gateway code</ExternalLink></li>
        <li><ExternalLink href={LINKS.sastaCode} className={quiet}>Sasta Ollama code</ExternalLink></li>
        <li><ExternalLink href={LINKS.linkedin} className={quiet}>LinkedIn</ExternalLink></li>
      </ul>
    </div>
  )
}
