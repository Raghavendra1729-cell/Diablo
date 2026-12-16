// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useState } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { Sheet } from '@/components/Sheet'
import { TraceDrawer } from '@/components/trace/TraceDrawer'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  document.body.style.overflow = ''
})

function Host() {
  const [id, setId] = useState<string | null>(null)
  return (
    <>
      <button onClick={() => setId('r1')}>How this was answered</button>
      {id && <TraceDrawer requestId={id} onClose={() => setId(null)} />}
    </>
  )
}

function open() {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })))
  render(<Host />)
  const opener = screen.getByRole('button', { name: 'How this was answered' })
  opener.focus()
  fireEvent.click(opener)
  return opener
}

describe('Sheet', () => {
  it('moves focus in, locks scroll, closes on Escape and returns focus', () => {
    const opener = open()
    const dialog = screen.getByRole('dialog', { name: 'How this was answered' })
    expect(dialog.contains(document.activeElement)).toBe(true)
    expect(document.body.style.overflow).toBe('hidden')
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(opener)
    expect(document.body.style.overflow).toBe('')
  })

  it('closes on a press on the backdrop', () => {
    open()
    fireEvent.mouseDown(screen.getByRole('dialog').parentElement as HTMLElement)
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('wraps Tab from the last control to the first', () => {
    render(
      <Sheet title="T" onClose={() => {}}>
        <button>last</button>
      </Sheet>,
    )
    const close = screen.getByRole('button', { name: 'Close' })
    const last = screen.getByRole('button', { name: 'last' })
    last.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(document.activeElement).toBe(close)
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(last)
  })
})
