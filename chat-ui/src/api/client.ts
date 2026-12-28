import type { StreamError } from './types'

export class ApiError extends Error {
  status: number
  retryAfter: number | null
  reason?: string

  constructor(message: string, status: number, retryAfter: number | null = null, reason?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.retryAfter = retryAfter
    this.reason = reason
  }
}

// The server ended a stream with an error event.
export class StreamFailed extends Error {
  error: StreamError

  constructor(error: StreamError) {
    super(error.message)
    this.name = 'StreamFailed'
    this.error = error
  }
}

// The connection is open but nothing arrives any more.
export class StreamStalled extends Error {
  constructor() {
    super('The stream went quiet.')
    this.name = 'StreamStalled'
  }
}

export async function toApiError(res: Response): Promise<ApiError> {
  const header = Number(res.headers.get('Retry-After'))
  const retryAfter = Number.isFinite(header) && header > 0 ? header : null
  let message = `Request failed with status ${res.status}.`
  let reason: string | undefined
  try {
    const body: unknown = await res.json()
    const { detail, reason: bodyReason } = (body ?? {}) as { detail?: unknown; reason?: unknown }
    if (typeof detail === 'string') message = detail
    if (typeof bodyReason === 'string') reason = bodyReason
  } catch {
    // body was not JSON, keep the default message
  }
  return new ApiError(message, res.status, retryAfter, reason)
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { headers: { Accept: 'application/json' }, signal })
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as T
}

export function isAbort(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError'
}
