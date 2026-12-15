export interface SseFrame {
  event: string
  data: string
}

export function createSseParser() {
  let buffer = ''
  let heldCr = ''

  function parseFrame(block: string): SseFrame | null {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line === '' || line.startsWith(':')) continue
      const colon = line.indexOf(':')
      const field = colon === -1 ? line : line.slice(0, colon)
      let value = colon === -1 ? '' : line.slice(colon + 1)
      if (value.startsWith(' ')) value = value.slice(1)
      if (field === 'event') event = value
      else if (field === 'data') data.push(value)
    }
    return data.length > 0 ? { event, data: data.join('\n') } : null
  }

  return {
    // A "\r" at the end of a chunk may be the first half of "\r\n", so wait for the next chunk.
    push(chunk: string): SseFrame[] {
      const text = heldCr + chunk
      heldCr = text.endsWith('\r') ? '\r' : ''
      buffer += text.slice(0, text.length - heldCr.length).replace(/\r\n?/g, '\n')
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() ?? ''
      const frames: SseFrame[] = []
      for (const block of blocks) {
        const frame = parseFrame(block)
        if (frame) frames.push(frame)
      }
      return frames
    },
    flush(): SseFrame[] {
      const frame = parseFrame(buffer + heldCr.replace('\r', '\n'))
      buffer = ''
      heldCr = ''
      return frame ? [frame] : []
    },
  }
}
