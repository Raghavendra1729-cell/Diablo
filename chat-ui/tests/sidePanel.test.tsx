// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { SidePanel } from '@/components/panel/SidePanel'
import { suggestionsFor } from '@/lib/suggestions'

afterEach(cleanup)

const suggestions = suggestionsFor({ booking: true })

describe('SidePanel', () => {
  it('sends an example question when it is clicked', () => {
    const onAsk = vi.fn()
    render(<SidePanel suggestions={suggestions} onAsk={onAsk} />)
    fireEvent.click(screen.getByRole('button', { name: 'What is he building right now?' }))
    expect(onAsk).toHaveBeenCalledWith('What is he building right now?')
  })

  it('shows all five examples and disables them while an answer streams', () => {
    render(<SidePanel suggestions={suggestions} onAsk={() => {}} askDisabled />)
    const buttons = screen.getAllByRole('button') as HTMLButtonElement[]
    expect(buttons).toHaveLength(5)
    expect(buttons.every((b) => b.disabled)).toBe(true)
  })

  it('shows no metrics, only the guide', () => {
    const { container } = render(<SidePanel suggestions={suggestions} onAsk={() => {}} />)
    expect(container.querySelector('dl')).toBeNull()
    expect(container.textContent).toContain('Status page')
  })

  it('shows the call line only when a voice number is set', () => {
    const { rerender } = render(<SidePanel suggestions={suggestions} onAsk={() => {}} />)
    expect(screen.queryByText(/Prefer to talk/)).toBeNull()
    rerender(<SidePanel suggestions={suggestions} onAsk={() => {}} voiceNumber="+1 555 0100" />)
    expect(screen.getByRole('link', { name: '+1 555 0100' }).getAttribute('href')).toBe('tel:+15550100')
  })
})
