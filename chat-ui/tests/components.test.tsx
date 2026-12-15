// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { KnowledgePanel, sortNewestFirst } from '@/components/panel/KnowledgePanel'
import { TraceDrawer } from '@/components/trace/TraceDrawer'
import type { IndexRepo } from '@/api/types'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('KnowledgePanel', () => {
  const repo = (name: string, at: string | null, status: IndexRepo['status'] = 'ok'): IndexRepo => ({
    full_name: `o/${name}`,
    indexed_sha: at ? 'abcdef123456' : null,
    indexed_at: at,
    status,
    last_error: null,
  })

  it('orders repos newest first with never-indexed last', () => {
    const sorted = sortNewestFirst([repo('old', '2026-01-01T00:00:00Z'), repo('none', null), repo('new', '2026-06-01T00:00:00Z')])
    expect(sorted.map((r) => r.full_name)).toEqual(['o/new', 'o/old', 'o/none'])
  })

  it('shows not available when the status call failed', () => {
    render(<KnowledgePanel data={null} unavailable />)
    expect(screen.getByText('Not available right now.')).toBeTruthy()
  })

  it('shows the last update line with a short sha, and a failed marker', () => {
    const at = new Date(Date.now() - 5 * 60_000).toISOString()
    render(
      <KnowledgePanel
        data={{ repos: [repo('alpha', at), repo('beta', null, 'failed')], jobs: { queued: 0, running: 0, failed: 1 }, chunks: null }}
        unavailable={false}
      />,
    )
    expect(screen.getByText('2 repositories and the resume. Last update: alpha, 5 min ago.')).toBeTruthy()
    expect(screen.getByText('failed')).toBeTruthy()
  })

  it('counts chunks when the index was built without repo rows', () => {
    render(<KnowledgePanel data={{ repos: [], jobs: { queued: 0, running: 0, failed: 0 }, chunks: 2767 }} unavailable={false} />)
    expect(screen.getByText('2767 searchable passages from his resume and repositories.')).toBeTruthy()
  })
})

describe('TraceDrawer', () => {
  it('says so when the trace is not found and closes on Escape', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'not found' }), { status: 404 })))
    const onClose = vi.fn()
    render(<TraceDrawer requestId="req_x" onClose={onClose} />)
    await screen.findByText('No trace was found for this answer.')
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})
