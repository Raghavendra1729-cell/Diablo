// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import ChatPage from '@/pages/ChatPage'
import { UNREACHABLE } from '@/lib/failures'
import { frame, sseBody } from './helpers'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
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
    const { container } = render(<ChatPage />, { wrapper: MemoryRouter })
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

describe('ChatPage side panel', () => {
  it('opens from the Guide button next to the message box, both inside main', () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 500 })))
    render(<ChatPage />, { wrapper: MemoryRouter })
    const main = within(screen.getByRole('main'))
    expect(main.getByLabelText('Message')).toBeTruthy()
    fireEvent.click(main.getByRole('button', { name: /^Guide/ }))
    expect(screen.getByRole('dialog', { name: 'What I can do' })).toBeTruthy()
  })

  it('sends an example question from the panel into the chat', async () => {
    const done = { response: 'He is building Diablo.', ui: null, booking_confirmed: false, booking_details: null }
    const stream = sseBody([frame('token', { text: 'He' }), frame('sources', []), frame('done', done)])
    const fetchMock = vi.fn(async (...[url]: [string, RequestInit?]) =>
      url.includes('/v1/chat/stream') ? new Response(stream, { status: 200 }) : new Response('{}', { status: 500 }),
    )
    vi.stubGlobal('fetch', fetchMock)
    render(<ChatPage />, { wrapper: MemoryRouter })
    fireEvent.click(screen.getAllByRole('button', { name: 'What is he building right now?' })[0]!)
    await screen.findByText('He is building Diablo.')
    const call = fetchMock.mock.calls.find(([url]) => String(url).includes('/v1/chat/stream'))!
    expect(JSON.parse(String(call[1]?.body)).message).toBe('What is he building right now?')
  })
})

describe('ChatPage when the server goes away', () => {
  it('says so at the composer as soon as a question fails, not at the next check', async () => {
    let up = true
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (!up) throw new TypeError('Failed to fetch')
        return url === '/ready' ? new Response('{"ready": true}') : new Response('{}', { status: 500 })
      }),
    )
    render(<ChatPage />, { wrapper: MemoryRouter })
    const box = screen.getByLabelText('Message')
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/ready', expect.anything()))
    up = false
    fireEvent.change(box, { target: { value: 'What did he build?' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(await screen.findByText(UNREACHABLE, { selector: 'p' })).toBeTruthy()
    expect(await screen.findByText(/^Diablo cannot be reached right now/)).toBeTruthy()
  })
})
