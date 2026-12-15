import { vi } from 'vitest'

export const enc = new TextEncoder()

export function sseBody(chunks: string[], hang = false): ReadableStream<Uint8Array> {
  let i = 0
  return new ReadableStream({
    pull(controller) {
      if (i < chunks.length) controller.enqueue(enc.encode(chunks[i++]))
      else if (!hang) controller.close()
      else return new Promise(() => {})
    },
  })
}

export function mockFetch(body: ReadableStream<Uint8Array>, init: ResponseInit = { status: 200 }) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(body, init)))
}

export const frame = (event: string, data: unknown) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
