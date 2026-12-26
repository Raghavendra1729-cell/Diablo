// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { EmptyState } from '@/components/chat/EmptyState'
import { SUGGESTIONS, suggestionsFor } from '@/lib/suggestions'

afterEach(cleanup)

describe('EmptyState', () => {
  it('offers the panel button only when a handler is given', () => {
    const { rerender } = render(<EmptyState />)
    expect(screen.queryByRole('button')).toBeNull()
    const onOpenPanel = vi.fn()
    rerender(<EmptyState onOpenPanel={onOpenPanel} />)
    fireEvent.click(screen.getByRole('button', { name: /example questions/ }))
    expect(onOpenPanel).toHaveBeenCalledTimes(1)
  })
})

describe('suggestionsFor', () => {
  const booking = SUGGESTIONS.find((s) => s.booking)!

  it('leaves out booking when the server has it switched off', () => {
    expect(suggestionsFor({ booking: false })).not.toContainEqual(booking)
    expect(suggestionsFor({ booking: true })).toContainEqual(booking)
  })

  it('has the five example questions', () => {
    expect(SUGGESTIONS.map((s) => s.text)).toEqual([
      'What are his current competitive programming ratings?',
      'What problems has he solved recently?',
      'What is he building right now?',
      'Explain how his llm-gateway project works',
      "I'd like to book a call with him",
    ])
  })

  it('leaves out questions already asked', () => {
    const first = SUGGESTIONS[0]!
    const left = suggestionsFor({ booking: false, asked: [` ${first.text.toUpperCase()} `] })
    expect(left).not.toContainEqual(first)
  })
})

describe('EmptyState starters', () => {
  it('asks a starter question when it is clicked and shows the repository count', () => {
    const onAsk = vi.fn()
    render(<EmptyState suggestions={SUGGESTIONS} onAsk={onAsk} repos={29} />)
    fireEvent.click(screen.getByRole('button', { name: 'What is he building right now?' }))
    expect(onAsk).toHaveBeenCalledWith('What is he building right now?')
    expect(screen.getByText('29')).toBeTruthy()
  })

  it('shows no count before the status has loaded', () => {
    const { container } = render(<EmptyState />)
    expect(container.textContent).not.toContain('repositories indexed')
  })
})
