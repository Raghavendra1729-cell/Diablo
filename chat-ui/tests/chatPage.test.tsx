// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ChatPage from '@/pages/ChatPage'
import { frame, sseBody } from './helpers'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('ChatPage live region', () => {
  it('has one aria-live element that announces the finished answer, and no log', async () => {
    const done = { response: 'Linga built an order book.', ui: null, booking_confirmed: false, booking_details: null }
    const stream = sseBody([frame('status', { stage: 'retrieving' }), frame('token', { text: 'Linga' }), frame('sources', []), frame('done', done)])
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        url.includes('/v1/chat/stream') ? new Response(stream, { status: 200 }) : new Response('{}', { status: 500 }),
      ),
    )
    const { container } = render(<ChatPage />)
    const box = screen.getByLabelText('Message')
    fireEvent.change(box, { target: { value: 'What did he build?' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    await screen.findByText('Linga built an order book.')
    const live = document.querySelectorAll('[aria-live]')
    expect(live).toHaveLength(1)
    expect(live[0]?.textContent).toBe('Answer ready')
    expect(container.querySelector('[role="log"]')).toBeNull()
  })
})
