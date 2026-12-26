// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import ChatPage from '@/pages/ChatPage'
import StatusPage from '@/pages/StatusPage'
import { chatTitle, CHAT_TITLE, STATUS_TITLE } from '@/lib/titles'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

const respond = (ready: unknown) =>
  vi.fn(async (url: string) =>
    url === '/ready' ? new Response(JSON.stringify(ready), { status: 200 }) : new Response('{}', { status: 500 }),
  )

describe('page titles', () => {
  it('names the chat after its first question, and the status page after itself', async () => {
    expect(chatTitle()).toBe(CHAT_TITLE)
    expect(chatTitle('  Which of his   projects use FastAPI? ')).toBe('Which of his projects use FastAPI? – Diablo')
    expect(chatTitle('x'.repeat(80))).toMatch(/^x{47}… – Diablo$/)

    vi.stubGlobal('fetch', respond({ ready: true }))
    render(<ChatPage />, { wrapper: MemoryRouter })
    await waitFor(() => expect(document.title).toBe(CHAT_TITLE))
    cleanup()
    render(
      <MemoryRouter>
        <StatusPage />
      </MemoryRouter>,
    )
    await waitFor(() => expect(document.title).toBe(STATUS_TITLE))
  })
})

describe('booking suggestion', () => {
  it('is offered only when /ready says booking is on', async () => {
    vi.stubGlobal('fetch', respond({ ready: true, features: { booking: false } }))
    render(<ChatPage />, { wrapper: MemoryRouter })
    await screen.findByRole('button', { name: /competitive programming ratings/ })
    await new Promise((r) => setTimeout(r, 0))
    expect(screen.queryByRole('button', { name: /book a call/ })).toBeNull()
    cleanup()

    vi.stubGlobal('fetch', respond({ ready: true, features: { booking: true } }))
    render(<ChatPage />, { wrapper: MemoryRouter })
    expect(await screen.findByRole('button', { name: /book a call/ })).toBeTruthy()
  })
})
