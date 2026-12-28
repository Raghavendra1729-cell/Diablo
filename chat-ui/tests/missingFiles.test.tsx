// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import App from '@/App'

// What an open tab meets after a deploy: these files no longer exist on the server.
vi.mock('@/components/trace/TraceDrawer', () => Promise.reject(new TypeError('gone')))
vi.mock('@/components/chat/Markdown', () => Promise.reject(new TypeError('gone')))
vi.mock('@/pages/StatusPage', () => Promise.reject(new TypeError('gone')))
vi.mock('@/pages/MatchPage', () => Promise.reject(new TypeError('gone')))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

it('keeps the chat when the files of the old build are gone', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 503 })))
  const base = { createdAt: 0, state: 'done' }
  const chat = [
    { ...base, id: 1, role: 'user', content: 'What did he build?' },
    { ...base, id: 2, role: 'assistant', content: 'An order book.', requestId: 'req_1' },
  ]
  sessionStorage.setItem('diablo.chat', JSON.stringify(chat))
  render(<App />, { wrapper: MemoryRouter })
  expect(await screen.findByText('An order book.')).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: 'How this was answered' }))
  await screen.findByText('This part could not be loaded.')
  expect(screen.getByText('An order book.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Close' }))
  expect(screen.queryByRole('dialog')).toBeNull()

  for (const page of ['Job match', 'Metrics']) {
    fireEvent.click(screen.getByRole('link', { name: page }))
    await screen.findByRole('link', { name: page, current: 'page' })
    await screen.findByText('This part could not be loaded.')
  }
  expect(screen.getByRole('link', { name: 'Chat' })).toBeTruthy()
  expect(JSON.parse(sessionStorage.getItem('diablo.chat')!)).toHaveLength(2)
})
