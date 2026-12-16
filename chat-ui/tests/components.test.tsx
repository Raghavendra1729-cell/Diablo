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
    await screen.findByText('No trace was found for this answer.')
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})
