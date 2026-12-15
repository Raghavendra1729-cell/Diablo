import { getJson } from './client'
import type { Trace, TraceChunk } from './types'

export function parseTrace(data: unknown): Trace {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error('The server returned an invalid trace.')
  }
  const t = data as Record<string, unknown>
  if (typeof t.request_id !== 'string' || !Array.isArray(t.stages) || !Array.isArray(t.chunks)) {
    throw new Error('The server returned an incomplete trace.')
  }
  const stages = t.stages.flatMap((x: unknown) => {
    const o = x as Record<string, unknown> | null
    return o && typeof o.name === 'string' && typeof o.ms === 'number' ? [{ name: o.name, ms: o.ms }] : []
  })
  const chunks = t.chunks.flatMap((x: unknown, i) => {
    const o = x as Record<string, unknown> | null
    if (!o || typeof o.repo !== 'string' || typeof o.path !== 'string') return []
    if (typeof o.start_line !== 'number' || typeof o.end_line !== 'number' || typeof o.score !== 'number') return []
    return [{ ...o, rank: typeof o.rank === 'number' ? o.rank : i + 1 } as TraceChunk]
  })
  return { ...(data as Trace), stages, chunks }
}

export const getTrace = async (requestId: string, signal?: AbortSignal) =>
  parseTrace(await getJson<unknown>(`/v1/trace/${encodeURIComponent(requestId)}`, signal))
