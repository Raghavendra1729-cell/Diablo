// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { Header } from '@/components/Header'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Header', () => {
  it('the readiness dot links to /status and says Diablo is ready', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ ready: true }), { status: 200 })),
    )

    render(
      <MemoryRouter>
        <Header />
      </MemoryRouter>,
    )

    const link = await screen.findByRole('link', { name: 'Diablo is ready' })
    expect(link.getAttribute('href')).toBe('/status')
  })

  it('says Diablo is starting when /ready is false', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ ready: false }), { status: 200 })),
    )

    render(
      <MemoryRouter>
        <Header />
      </MemoryRouter>,
    )

    const link = await screen.findByRole('link', {
      name: 'Diablo is starting up, the first answer can take a minute',
    })
    expect(link.getAttribute('href')).toBe('/status')
  })

  it('says checking before /ready answers', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))

    render(
      <MemoryRouter>
        <Header />
      </MemoryRouter>,
    )

    const link = screen.getByRole('link', { name: 'Checking whether Diablo is up' })
    expect(link.getAttribute('href')).toBe('/status')
  })

  it('says Diablo cannot be reached when /ready fails to load', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    render(
      <MemoryRouter>
        <Header />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('link', { name: 'Offline, Diablo cannot be reached right now' })).toBeTruthy()
  })

  it('has the three pages in order and marks the open one', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
    render(
      <MemoryRouter initialEntries={['/match']}>
        <Header />
      </MemoryRouter>,
    )
    const links = within(screen.getByRole('navigation', { name: 'Pages' })).getAllByRole('link')
    expect(links.map((l) => [l.textContent, l.getAttribute('href')])).toEqual([
      ['Chat', '/'],
      ['Job match', '/match'],
      ['Metrics', '/status'],
    ])
    expect(links.map((l) => l.getAttribute('aria-current'))).toEqual([null, 'page', null])
  })
})
