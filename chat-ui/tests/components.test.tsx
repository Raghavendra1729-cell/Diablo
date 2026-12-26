// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { TraceDrawer } from '@/components/trace/TraceDrawer'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('TraceDrawer', () => {
  it('says so when the trace is not found and closes on Escape', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'not found' }), { status: 404 })))
    const onClose = vi.fn()
    render(<TraceDrawer requestId="req_x" onClose={onClose} />)
    await screen.findByText('No details are stored for this answer.')
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  const chunk = { repo: 'o/llm-gateway', path: 'app/router.py', sha: 'a'.repeat(40), start_line: 1, end_line: 40, score: 0.6667, rank: 1 }
  const open = async (trace: object) => {
    const body = { request_id: 'req_x', channel: 'web', created_at: 'now', provider: 'gateway', fallback: false, tools: [], stages: [], chunks: [], ...trace }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status: 200 })))
    render(<TraceDrawer requestId="req_x" onClose={() => {}} />)
    await screen.findByText('Time per step')
    return screen.getByRole('dialog').textContent ?? ''
  }

  it('shows what was found and what was listed, with the score as an order and not a percentage', async () => {
    const text = await open({ chunks: [{ ...chunk, kind: 'code', used: true }, { ...chunk, path: 'README.md', score: 0.25, rank: 2, kind: 'doc', used: false }] })
    expect(text).toContain('The model read 2 passages; 1 is listed under the answer.')
    expect(screen.getAllByText('listed as a source', { exact: false })).toHaveLength(1)
    expect(text).toContain('0.67')
    expect(text).not.toContain('%')
  })

  it('does not claim to know what else was found on an older trace', async () => {
    const text = await open({ chunks: [chunk] })
    expect(text).toContain('router.py')
    expect(text).not.toContain('The model read')
  })

  it('shows a new step under its own name and takes the total from the server', async () => {
    const text = await open({ total_ms: 2500, stages: [{ name: 'retrieve', ms: 100 }, { name: 'embed_query', ms: 60 }], parts: [{ name: 'read_code', ms: 70, part_of: 'retrieve' }, { name: 'odd', ms: 1, part_of: 'gone' }], tools: [{ name: 'read_file', ok: false, ms: 40 }] })
    expect(text).toContain('Finding sources100 ms')
    expect(text).toContain('Embed query60 ms')
    expect(text).toContain('Reading code files70 ms')
    expect(text).not.toContain('Odd')
    expect(text).toContain('total 2.5 s')
    expect(text).toContain('failed, 40 ms')
  })
})
