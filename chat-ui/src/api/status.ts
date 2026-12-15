import { getJson } from './client'
import type { IndexStatus, ServiceStatus } from './types'

export const getStatus = (signal?: AbortSignal) => getJson<ServiceStatus>('/v1/status', signal)

export const getIndexStatus = (signal?: AbortSignal) =>
  getJson<IndexStatus>('/v1/index/status', signal)

export async function getReady(signal?: AbortSignal): Promise<boolean> {
  const data = await getJson<{ ready?: unknown }>('/ready', signal)
  return data.ready === true
}
