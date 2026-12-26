import { describe, expect, it } from 'vitest'
import { count, fmtDay, fmtDuration, fmtSeconds, NBSP, NOT_MEASURED, plural, relativeTime, secondsAgo } from '@/lib/format'

const now = Date.parse('2026-12-14T12:00:00Z')
const ago = (ms: number) => new Date(now - ms).toISOString()

describe('relativeTime', () => {
  it('formats minutes, hours and days', () => {
    expect(relativeTime(ago(30_000), now)).toBe('just now')
    expect(relativeTime(ago(3 * 60_000 + 20_000), now)).toBe('3 min ago')
    expect(relativeTime(ago(2 * 3600_000), now)).toBe('2 h ago')
    expect(relativeTime(ago(3 * 86400_000), now)).toBe('3 d ago')
  })

  it('does not go negative for a timestamp slightly in the future', () => {
    expect(relativeTime(ago(-5000), now)).toBe('just now')
  })
})

describe('number formatting', () => {
  it('shows null as not measured, never 0', () => {
    expect(count(null)).toBe(NOT_MEASURED)
    expect(count(undefined)).toBe(NOT_MEASURED)
    expect(fmtSeconds(null)).toBe(NOT_MEASURED)
  })

  it('keeps a real zero, and says less than one for a step that took no measurable time', () => {
    expect(count(0)).toBe(0)
    expect(fmtDuration(0)).toBe(`<1${NBSP}ms`)
  })
})

describe('words', () => {
  it('uses the singular for one', () => {
    expect(plural(1, 'answer')).toBe('1 answer')
    expect(plural(0, 'answer')).toBe('0 answers')
    expect(plural(2, 'push', 'pushes')).toBe('2 pushes')
  })

  it('writes a day in UTC, whatever the time of day', () => {
    expect(fmtDay('2026-12-15T23:59:00Z')).toBe('15 Dec 2026')
    expect(fmtDay('2026-12-15')).toBe('15 Dec 2026')
  })
})

describe('secondsAgo', () => {
  it('counts whole seconds, and says just now for the first two', () => {
    expect(secondsAgo(1000, 13_500)).toBe('12 seconds ago')
    expect(secondsAgo(1000, 2999)).toBe('just now')
    expect(secondsAgo(1000, 3000)).toBe('2 seconds ago')
    expect(secondsAgo(5000, 1000)).toBe('just now')
  })
})
