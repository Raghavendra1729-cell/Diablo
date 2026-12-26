import type { ServiceStatus } from '@/api/types'
import { count, relativeTime } from '@/lib/format'
import { GATEWAY_STATE, isSimulated, providerInfo } from '@/lib/providers'
import { Metric } from './Metric'
import { More, Rows, Section } from './Section'

type GatewayProvider = NonNullable<ServiceStatus['providers']['gateway']['providers']>[number]

const LEAD: Record<ServiceStatus['providers']['gateway']['state'], string> = {
  up: 'The model gateway is up.',
  down: 'The model gateway does not answer right now.',
  unknown: 'The model gateway answered in a way Diablo does not understand.',
  off: 'No model gateway is set up here.',
}

function Provider({ provider: p }: { provider: GatewayProvider }) {
  const { label, how } = providerInfo(p.name)
  return <Metric label={label} how={how} value={`${p.healthy ? 'up' : 'down'}${p.last_seen ? `, seen ${relativeTime(p.last_seen)}` : ''}`} tone={p.healthy ? 'ok' : 'danger'} mono />
}

export function ProvidersSection({ status }: { status: ServiceStatus }) {
  const { gateway, fallbacks_24h: fallbacks, errors_24h: errors } = status.providers
  const real = gateway.providers?.filter((p) => !isSimulated(p.name)) ?? []
  const simulated = gateway.providers?.filter((p) => isSimulated(p.name)) ?? []
  return (
    <Section title="Model providers" lead={LEAD[gateway.state]}>
      <Rows>
        <Metric label="Gateway" how="Read from the public status of the gateway." value={GATEWAY_STATE[gateway.state]} tone={gateway.state === 'up' ? 'ok' : gateway.state === 'down' ? 'danger' : undefined} mono />
        {real.map((p) => (
          <Provider key={p.name} provider={p} />
        ))}
      </Rows>
      <More label="Failures in the last 24 hours">
        <Rows>
          <Metric label="Answers around the gateway" how="The gateway failed, so Diablo called the provider directly." value={count(fallbacks)} empty={fallbacks === null} mono />
          <Metric label="Model down" how="Questions without an answer because the model could not be reached." value={count(errors?.model_unavailable)} empty={errors?.model_unavailable == null} mono />
          <Metric label="Model busy" how="Questions told to come back because the model did not start in time." value={count(errors?.model_busy)} empty={errors?.model_busy == null} mono />
        </Rows>
      </More>
      {simulated.length > 0 && (
        <More label="Simulated providers">
          <p className="mb-3 max-w-[60ch] text-sm text-muted">They are for the gateway's own demo page and never answer Diablo.</p>
          <Rows>
            {simulated.map((p) => (
              <Metric key={p.name} label={p.name} value={p.healthy ? 'up' : 'down'} mono />
            ))}
          </Rows>
        </More>
      )}
    </Section>
  )
}
