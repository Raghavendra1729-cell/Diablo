import type { StreamError } from './types'

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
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
  let message = `Request failed with status ${res.status}.`
  try {
    const { detail } = ((await res.json()) ?? {}) as { detail?: unknown }
    if (typeof detail === 'string') message = detail
  } catch {
    // body was not JSON, keep the default message
  }
  return new ApiError(message, res.status)
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { headers: { Accept: 'application/json' }, signal })
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as T
}

export function isAbort(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError'
}
