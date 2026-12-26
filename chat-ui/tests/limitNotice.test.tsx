// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { LimitNotice } from '@/components/chat/LimitNotice'
import { fmtWait, LIMIT_TEXT, LIMITS_NOTE, toLimit, type Limit } from '@/lib/limits'

const NOW = Date.parse('2026-12-27T10:00:00Z')

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(NOW)
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

const show = (limit: Limit, more: { canRetry?: boolean; onRetry?: () => void } = {}) =>
  render(<LimitNotice limit={limit} canRetry={more.canRetry ?? true} disabled={false} onRetry={more.onRetry ?? (() => {})} />)

const askAgain = () => screen.getByRole('button', { name: 'Ask again' }) as HTMLButtonElement

describe('LimitNotice', () => {
  it('counts down and lets the question be sent again only at the end', () => {
    const onRetry = vi.fn()
    const { container } = show({ reason: 'visitor', until: NOW + 5000 }, { onRetry })
    expect(container.textContent).toContain('Ask again in 5 s')
    expect(container.textContent).toContain('Your question above is kept.')
    expect(askAgain().disabled).toBe(true)
    act(() => void vi.advanceTimersByTime(3000))
    expect(container.textContent).toContain('Ask again in 2 s')
    act(() => void vi.advanceTimersByTime(2000))
    expect(container.textContent).toContain('You can ask again now.')
    fireEvent.click(askAgain())
    expect(onRetry).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('is right after a reload or a sleeping tab, because it reads the clock', () => {
    show({ reason: 'visitor', until: NOW - 1000 })
    expect(askAgain().disabled).toBe(false)
  })

  it('gives the hour for a long wait', () => {
    const { container } = show({ reason: 'budget', until: NOW + 14 * 3600_000 })
    expect(container.textContent).toMatch(/Ask again in 14 h 0 min, at \d\d:\d\d your time/)
  })

  it('names no time when the server gave none, and offers no button on an older reply', () => {
    const { container } = show({ reason: 'shared', until: null })
    expect(container.textContent).toContain('Wait a moment')
    expect(askAgain().disabled).toBe(false)
    cleanup()
    show({ reason: 'shared', until: NOW + 5000 }, { canRetry: false })
    expect(screen.queryByRole('button')).toBeNull()
  })
})

describe('limits', () => {
  it('maps the reasons of the gateway and rounds the wait up', () => {
    expect(toLimit('user_rate_limit_exceeded', 2.2, 0)).toEqual({ reason: 'visitor', until: 3000 })
    expect(toLimit('rate_limit_exceeded', 1, 0).reason).toBe('shared')
    expect(toLimit(undefined, null, 0)).toEqual({ reason: 'shared', until: null })
  })

  it('never states the size of a limit, because the gateway does not send it', () => {
    const texts = [LIMITS_NOTE, ...Object.values(LIMIT_TEXT).flatMap((t) => [t.title, t.detail])]
    expect(texts.filter((t) => /\d/.test(t))).toEqual([])
  })

  it('writes short and long waits', () => {
    expect([59, 60, 125, 3600, 5000].map(fmtWait)).toEqual(['59 s', '1 min 00 s', '2 min 05 s', '1 h 0 min', '1 h 23 min'])
  })
})
