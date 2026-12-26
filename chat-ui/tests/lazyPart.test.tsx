// @vitest-environment jsdom
import { Suspense, type ComponentType } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { NewVersion } from '@/components/NewVersion'
import { lazyPart } from '@/lib/lazyPart'
import { reloadPage } from '@/lib/page'

vi.mock('@/lib/page', () => ({ reloadPage: vi.fn() }))

const Part = () => <p>the part</p>
const gone = () => Promise.reject<ComponentType>(new TypeError('Failed to fetch dynamically imported module'))
const here = async () => Part

function show(load: () => Promise<ComponentType>, options?: { mayReload?: boolean }) {
  const Lazy = lazyPart(load, NewVersion, options)
  render(
    <>
      <p>the chat</p>
      <Suspense fallback={<p>loading</p>}>
        <Lazy />
      </Suspense>
    </>,
  )
}

const server = (reply: () => Promise<Response>) => vi.stubGlobal('fetch', vi.fn(reply))

beforeEach(() => {
  vi.mocked(reloadPage).mockClear()
  sessionStorage.clear()
  server(async () => new Response('{}'))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('lazyPart', () => {
  it('shows the part when its file loads', async () => {
    show(here)
    expect(await screen.findByText('the part')).toBeTruthy()
  })

  it('keeps the rest of the page when the file is gone, and offers a reload', async () => {
    show(gone)
    fireEvent.click(await screen.findByRole('button', { name: 'Reload' }))
    expect(reloadPage).toHaveBeenCalledTimes(1)
    expect(screen.getByText('the chat')).toBeTruthy()
    expect(screen.getByText(/Your chat is kept/)).toBeTruthy()
  })

  it('never reloads by itself unless it may', async () => {
    show(gone)
    await screen.findByRole('button', { name: 'Reload' })
    expect(reloadPage).not.toHaveBeenCalled()
  })

  it('reloads once by itself, and shows the notice when that did not help', async () => {
    show(gone, { mayReload: true })
    await waitFor(() => expect(reloadPage).toHaveBeenCalledTimes(1))
    expect(screen.queryByRole('button')).toBeNull()
    cleanup()
    // The page after the reload: the file is still gone.
    show(gone, { mayReload: true })
    await screen.findByRole('button', { name: 'Reload' })
    expect(reloadPage).toHaveBeenCalledTimes(1)
  })

  it('may reload again for a later deploy, once the part has loaded in between', async () => {
    show(gone, { mayReload: true })
    await waitFor(() => expect(reloadPage).toHaveBeenCalledTimes(1))
    cleanup()
    show(here, { mayReload: true })
    await screen.findByText('the part')
    cleanup()
    show(gone, { mayReload: true })
    await waitFor(() => expect(reloadPage).toHaveBeenCalledTimes(2))
  })

  it.each([
    ['is away', () => Promise.reject(new TypeError('Failed to fetch'))],
    ['answers with an error', async () => new Response('', { status: 502 })],
  ])('does not reload by itself while the server %s', async (_, reply) => {
    server(reply)
    show(gone, { mayReload: true })
    await screen.findByRole('button', { name: 'Reload' })
    expect(reloadPage).not.toHaveBeenCalled()
  })

  it('does not reload by itself when it cannot remember that it did', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('blocked')
    })
    show(gone, { mayReload: true })
    await screen.findByRole('button', { name: 'Reload' })
    expect(reloadPage).not.toHaveBeenCalled()
  })
})
