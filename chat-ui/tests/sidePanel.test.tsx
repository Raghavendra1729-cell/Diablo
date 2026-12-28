// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render as renderBare, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { SidePanel } from '@/components/panel/SidePanel'
import { suggestionsFor } from '@/lib/suggestions'

afterEach(cleanup)

const render = (ui: ReactElement) => renderBare(ui, { wrapper: MemoryRouter })

const suggestions = suggestionsFor({ booking: true })

describe('SidePanel', () => {
  it('sends an example question when it is clicked', () => {
    const onAsk = vi.fn()
    render(<SidePanel suggestions={suggestions} onAsk={onAsk} />)
    fireEvent.click(screen.getByRole('button', { name: 'What is he building right now?' }))
    expect(onAsk).toHaveBeenCalledWith('What is he building right now?')
  })

  it('disables the example questions while an answer streams, the link to the job match stays', () => {
    render(<SidePanel suggestions={suggestions} onAsk={() => {}} askDisabled />)
    const buttons = screen.getAllByRole('button') as HTMLButtonElement[]
    expect(buttons).toHaveLength(5)
    expect(buttons.every((b) => b.disabled)).toBe(true)
    expect(screen.getByRole('link', { name: 'Check a job description against his work' }).getAttribute('href')).toBe('/match')
  })

  it('says that a call can be booked only when booking is on', () => {
    const { rerender } = render(<SidePanel suggestions={suggestions} onAsk={() => {}} />)
    expect(screen.getByText('Book a call with him.')).toBeTruthy()
    rerender(<SidePanel suggestions={suggestionsFor({ booking: false })} onAsk={() => {}} />)
    expect(screen.queryByText('Book a call with him.')).toBeNull()
  })

  it('links to the metrics page and to the projects', () => {
    render(<SidePanel suggestions={suggestions} onAsk={() => {}} />)
    const href = (name: RegExp) => screen.getByRole('link', { name }).getAttribute('href')
    expect(href(/Metrics/)).toBe('/status')
    expect(href(/LLM gateway/)).toBe('https://gateway-raghav.duckdns.org')
    expect(href(/Diablo code/)).toBe('https://github.com/Raghavendra1729-cell/Diablo')
    expect(href(/Gateway code/)).toBe('https://github.com/Raghavendra1729-cell/llm-gateway')
    expect(href(/Sasta Ollama code/)).toBe('https://github.com/Raghavendra1729-cell/sasta-ollama')
    expect(href(/LinkedIn/)).toBe('https://linkedin.com/in/raghavendra-linga')
  })

  it('shows the call line only when a voice number is set', () => {
    const { rerender } = render(<SidePanel suggestions={suggestions} onAsk={() => {}} />)
    expect(screen.queryByText(/phone line/)).toBeNull()
    rerender(<SidePanel suggestions={suggestions} onAsk={() => {}} voiceNumber="+1 555 0100" />)
    expect(screen.getByRole('link', { name: '+1 555 0100' }).getAttribute('href')).toBe('tel:+15550100')
  })
})
