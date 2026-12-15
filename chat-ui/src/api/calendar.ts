import { getJson } from './client'

export async function getSlots(date: string, signal?: AbortSignal): Promise<string[]> {
  const data = await getJson<{ slots?: unknown }>(
    `/v1/calendar/slots?date=${encodeURIComponent(date)}`,
    signal,
  )
  return Array.isArray(data.slots) ? data.slots.filter((s): s is string => typeof s === 'string') : []
}
