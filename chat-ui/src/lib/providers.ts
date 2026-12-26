import type { ServiceStatus } from '@/api/types'

type GatewayState = ServiceStatus['providers']['gateway']['state']

export const GATEWAY_STATE: Record<GatewayState, string> = {
  up: 'up',
  down: 'down',
  unknown: 'state unknown',
  off: 'not in use',
}

// The name the gateway gives the hosted provider that answers Diablo.
export const MODEL_PROVIDER = 'hf'

// The gateway also lists the simulated providers of its own demo page. They never answer Diablo.
export function providerInfo(name: string): { label: string; how: string } {
  if (name === MODEL_PROVIDER) return { label: 'Hugging Face', how: 'The hosted model behind the answers. Up means the gateway would send it a question now.' }
  if (name.startsWith('sim-')) return { label: name, how: "A simulated provider for the gateway's own demo page. It never answers Diablo." }
  return { label: name, how: 'Up means the gateway would send it a question now.' }
}
