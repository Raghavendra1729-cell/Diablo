import { getJson } from './client'
import type { IndexStatus, LiveReport, ServiceStatus } from './types'

export const getStatus = (signal?: AbortSignal) => getJson<ServiceStatus>('/v1/status', signal)

export const getLive = (signal?: AbortSignal) => getJson<LiveReport>('/v1/live', signal)

export const getIndexStatus = (signal?: AbortSignal) =>
  getJson<IndexStatus>('/v1/index/status', signal)

export interface ReadyReport {
  ready: boolean
  booking: boolean
}

// /ready answers 503 while the index is empty, but the body still says which features are on.
export async function getReady(signal?: AbortSignal): Promise<ReadyReport> {
  const res = await fetch('/ready', { headers: { Accept: 'application/json' }, signal })
  let body: { ready?: unknown; features?: { booking?: unknown } } = {}
  try {
    body = ((await res.json()) ?? {}) as typeof body
  } catch {
    // not JSON: treat as not ready
  }
  return { ready: res.ok && body.ready === true, booking: body.features?.booking === true }
}
