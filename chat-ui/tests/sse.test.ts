import { describe, expect, it } from 'vitest'
import { createSseParser } from '@/lib/sse'

describe('createSseParser', () => {
  it('joins a frame split across chunks', () => {
    const p = createSseParser()
    expect(p.push('event: token\nda')).toEqual([])
    expect(p.push('ta: {"text":"hi"}\n')).toEqual([])
    expect(p.push('\n')).toEqual([{ event: 'token', data: '{"text":"hi"}' }])
  })

  it('returns several frames from one chunk and keeps the trailing partial one', () => {
    const p = createSseParser()
    const frames = p.push('event: a\ndata: 1\n\nevent: b\ndata: 2\n\nevent: c\ndata: 3')
    expect(frames.map((f) => f.event)).toEqual(['a', 'b'])
    expect(p.push('\n\n')).toEqual([{ event: 'c', data: '3' }])
  })

  it('handles CRLF line endings and comments', () => {
    const p = createSseParser()
    expect(p.push(': ping\r\n\r\nevent: x\r\ndata: y\r\n\r\n')).toEqual([{ event: 'x', data: 'y' }])
  })

  it('does not split a frame when CR and LF arrive in different chunks', () => {
    const p = createSseParser()
    expect(p.push('event: x\r\ndata: a\r')).toEqual([])
    expect(p.push('\ndata: b\r\n\r')).toEqual([])
    expect(p.push('\n')).toEqual([{ event: 'x', data: 'a\nb' }])
  })

  it('flush returns a last frame that has no blank line after it', () => {
    const p = createSseParser()
    expect(p.push('event: done\ndata: {}\n')).toEqual([])
    expect(p.flush()).toEqual([{ event: 'done', data: '{}' }])
    expect(p.flush()).toEqual([])
  })

  it('splits a CRLF pair that arrives in two chunks', () => {
    const p = createSseParser()
    expect(p.push('event: x\r\ndata: y\r')).toEqual([])
    expect(p.push('\n\r\n')).toEqual([{ event: 'x', data: 'y' }])
  })
})
