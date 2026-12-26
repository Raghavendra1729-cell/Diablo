import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { ExternalLink } from '@/components/ExternalLink'
import { LINKS } from '@/lib/links'
import type { ServiceStatus } from '@/api/types'
import { GATEWAY_STATE, MODEL_PROVIDER } from '@/lib/providers'

function Step({ name, state, children, links }: { name: string; state?: string; children: ReactNode; links: ReactNode }) {
  return (
    <li className="relative group ml-1.5 border-l-2 border-line pb-6 pl-5 last:pb-0 lg:ml-0 lg:border-l-0 lg:pt-5 lg:pb-0 lg:pl-0">
      <span aria-hidden="true" className="absolute top-0 -right-5 left-0 hidden h-0.5 bg-line group-last:right-0 lg:block" />
      <span aria-hidden="true" className="absolute top-1 -left-[7px] size-3 rounded-[3px] bg-accent lg:-top-[5px] lg:left-0" />
      <h3 className="text-sm font-semibold text-ink">
        {name}
        {state && <span className="font-normal text-muted">, {state}</span>}
      </h3>
      <p className="mt-1 text-sm text-muted">{children}</p>
      <p className="mt-2 flex gap-4 text-sm">{links}</p>
    </li>
  )
}

// The path of one question, in order. It needs no numbers, so it also shows when the status cannot be read.
export function HowItFits({ status }: { status: ServiceStatus | null }) {
  const gateway = status?.providers.gateway
  const model = gateway?.providers?.find((p) => p.name === MODEL_PROVIDER)
  return (
    <section aria-labelledby="fits" className="py-10">
      <h2 id="fits" className="mb-5 text-base font-semibold text-ink">
        How it fits together
      </h2>
      <ol className="grid gap-x-5 lg:grid-cols-4">
        <Step name="You" links={<Link to="/" className="rounded-control text-accent underline underline-offset-2">Ask something</Link>}>
          Type a question in the chat.
        </Step>
        <Step name="Diablo" state={status ? `version ${status.version.slice(0, 7)}` : undefined} links={<ExternalLink href={LINKS.diabloCode}>Code</ExternalLink>}>
          Finds the sources, looks up live data and writes the prompt.
        </Step>
        <Step
          name="LLM gateway"
          state={gateway && GATEWAY_STATE[gateway.state]}
          links={
            <>
              <ExternalLink href={LINKS.gatewayLive}>Open</ExternalLink>
              <ExternalLink href={LINKS.gatewayCode}>Code</ExternalLink>
            </>
          }
        >
          Checks the limits, holds the keys and picks a provider.
        </Step>
        <Step name="Hugging Face" state={model && (model.healthy ? 'up' : 'down')} links={null}>
          Runs the hosted model that writes the answer.
        </Step>
      </ol>
      <p className="mt-6 max-w-[68ch] text-sm text-muted">
        There is a third project, <ExternalLink href={LINKS.sastaCode}>Sasta Ollama</ExternalLink>, a model server. It runs only on Linga's Mac, where it can take the
        place of Hugging Face. It is not part of this site.
      </p>
    </section>
  )
}
