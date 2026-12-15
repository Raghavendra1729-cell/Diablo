import { describe, expect, it } from 'vitest'
import { fmtMs, fmtScore, fmtSeconds, NOT_MEASURED, relativeTime, secondsAgo } from '@/lib/format'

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
    expect(fmtMs(null)).toBe(NOT_MEASURED)
    expect(fmtSeconds(null)).toBe(NOT_MEASURED)
    expect(fmtScore(null)).toBe(NOT_MEASURED)
  })

  it('keeps a real zero', () => {
    expect(fmtMs(0)).toBe('0 ms')
    expect(fmtScore(0)).toBe('0.00')
  })
})

describe('secondsAgo', () => {
  it('counts whole seconds and handles one', () => {
    expect(secondsAgo(1000, 13_500)).toBe('12 seconds ago')
    expect(secondsAgo(1000, 2000)).toBe('1 second ago')
    expect(secondsAgo(5000, 1000)).toBe('0 seconds ago')
  })
})
