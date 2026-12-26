import { describe, expect, it } from 'vitest'
import { parseTrace } from '@/api/trace'

const chunk = { repo: 'o/r', path: 'a.py', sha: 'abc', start_line: 1, end_line: 2, score: 0.4, rank: 1 }
const base = { request_id: 'req_1', channel: 'web', created_at: 'now', provider: null, fallback: false }

describe('parseTrace', () => {
  it('throws on a non-object or a missing request id, stages or chunks', () => {
    expect(() => parseTrace(null)).toThrow()
    expect(() => parseTrace([])).toThrow()
    expect(() => parseTrace({ ...base, stages: [], chunks: 'x' })).toThrow()
    expect(() => parseTrace({ ...base, request_id: 3, stages: [], chunks: [] })).toThrow()
  })

  it('keeps the tools with their time and drops malformed ones', () => {
    const trace = parseTrace({ ...base, stages: [], chunks: [], tools: [{ name: 'read_file', ok: true, ms: 40, routed: true }, { name: 'x' }, null] })
    expect(trace.tools).toEqual([{ name: 'read_file', ok: true, ms: 40 }])
  })

  it('drops bad stages and chunks and defaults rank to its position in the list', () => {
    const noRank = { ...chunk, rank: undefined }
    const trace = parseTrace({
      ...base,
      stages: [{ name: 'retrieve', ms: 12 }, { name: 'write' }, null],
      chunks: [chunk, { ...chunk, path: 3 }, { ...chunk, score: 'x' }, noRank],
    })
    expect(trace.stages).toEqual([{ name: 'retrieve', ms: 12 }])
    expect(trace.chunks).toHaveLength(2)
    expect(trace.chunks[1]?.rank).toBe(4)
    expect(trace.tools).toEqual([])
    expect(trace.parts).toEqual([])
  })
})
