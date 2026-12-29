// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import type { ServiceStatus } from '@/api/types'
import { EmptyState } from '@/components/chat/EmptyState'
import { SUGGESTIONS, suggestionsFor } from '@/lib/suggestions'

afterEach(cleanup)

describe('suggestionsFor', () => {
  const booking = SUGGESTIONS.find((s) => s.booking)!

  it('leaves out booking when the server has it switched off', () => {
    expect(suggestionsFor({ booking: false })).not.toContainEqual(booking)
    expect(suggestionsFor({ booking: true })).toContainEqual(booking)
  })

  it('has the example questions in the order of a recruiter, the job match second', () => {
    expect(SUGGESTIONS.map((s) => s.text)).toEqual([
      'Who is he and what has he built?',
      'Check a job description against his work',
      'Explain how his llm-gateway project works',
      'What is he building right now?',
      'What are his current competitive programming ratings?',
      "I'd like to book a call with him",
    ])
  })

  it('leaves out questions already asked', () => {
    const first = SUGGESTIONS[0]!
    const left = suggestionsFor({ booking: false, asked: [` ${first.text.toUpperCase()} `] })
    expect(left).not.toContainEqual(first)
  })
})

describe('EmptyState', () => {
  const status: ServiceStatus = {
    version: 'abc1234',
    index: { repos: 30, last_indexed_at: null, push_to_searchable_s: { p50: null, p95: null, n: 0 } },
    eval: null,
    answer_eval: { right: 72, n: 78, groups: {}, lookup_only: 4, run_at: '2026-12-28T09:30:28Z', server_version: '2b368e0' },
    latency_ms: { first_token: { p50: 1274, p95: 2044 }, total: { p50: 1532, p95: 3000 }, n: 60 },
    providers: { gateway: { url_configured: true, state: 'up', providers: null }, fallbacks_24h: null },
    features: { booking: false, voice: false },
  }
  const show = (status: ServiceStatus | null, onAsk = () => {}) =>
    render(<EmptyState suggestions={SUGGESTIONS} onAsk={onAsk} status={status} />, { wrapper: MemoryRouter })
  const facts = () => screen.getAllByRole('listitem').map((li) => li.textContent?.replace(/\u00a0/g, ' ')).slice(3)

  it('offers three starters: a question goes into the chat, the job match is a link', () => {
    const onAsk = vi.fn()
    show(status, onAsk)
    fireEvent.click(screen.getByRole('button', { name: 'Who is he and what has he built?' }))
    expect(onAsk).toHaveBeenCalledWith('Who is he and what has he built?')
    expect(screen.getByRole('link', { name: 'Check a job description against his work' }).getAttribute('href')).toBe('/match')
    expect(screen.getByRole('list', { name: 'Questions to start with' }).children).toHaveLength(3)
  })

  it('shows three measured numbers, and leaves out one that is not known', () => {
    show(status)
    expect(facts()).toEqual(['30 repositories indexed', '72 of 78 test questions passed, 28 Dec 2026', '1.3 s to the first word (median)'])
    cleanup()
    show({ ...status, answer_eval: null, latency_ms: { ...status.latency_ms, first_token: { p50: null, p95: null } } })
    expect(facts()).toEqual(['30 repositories indexed'])
  })

  it('shows no number before the status has loaded', () => {
    show(null)
    expect(screen.queryByText(/repositories indexed/)?.closest('ul')?.className).toContain('invisible')
  })
})
