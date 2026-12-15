// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { EmptyState } from '@/components/chat/EmptyState'
import { SUGGESTIONS, suggestionsFor } from '@/lib/suggestions'

afterEach(cleanup)

describe('EmptyState', () => {
  it('shows the tel link only when a number is set', () => {
    render(<EmptyState suggestions={[]} onSelect={() => {}} />)
    expect(screen.queryByRole('link')).toBeNull()
    cleanup()
    render(<EmptyState suggestions={[]} onSelect={() => {}} voiceNumber="+91 98765 43210" />)
    expect(screen.getByRole('link').getAttribute('href')).toBe('tel:+919876543210')
    cleanup()
    render(<EmptyState suggestions={[]} onSelect={() => {}} voiceNumber="call us" />)
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('sends a suggestion when it is picked', () => {
    const onSelect = vi.fn()
    render(<EmptyState suggestions={suggestionsFor({ booking: false })} onSelect={onSelect} />)
    fireEvent.click(screen.getByRole('button', { name: /LeetCode rating/ }))
    expect(onSelect).toHaveBeenCalledWith('What is his LeetCode rating?')
  })
})

describe('suggestionsFor', () => {
  const booking = SUGGESTIONS.find((s) => s.booking)!

  it('leaves out booking when the server has it switched off', () => {
    expect(suggestionsFor({ booking: false })).not.toContainEqual(booking)
    expect(suggestionsFor({ booking: true })).toContainEqual(booking)
  })

  it('labels the HTTP server question by the README it is answered from', () => {
    const starter = SUGGESTIONS.find((s) => /HTTP server/.test(s.text))!
    expect(starter.from).toBe('readme')
    expect(SUGGESTIONS.map((s) => s.from)).not.toContain('code')
  })

  it('leaves out questions already asked', () => {
    const first = SUGGESTIONS[0]!
    const left = suggestionsFor({ booking: false, asked: [` ${first.text.toUpperCase()} `] })
    expect(left).not.toContainEqual(first)
  })
})
