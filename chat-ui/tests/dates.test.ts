import { afterEach, expect, it, vi } from 'vitest'
import { fmtDay, visitorTime } from '@/lib/dates'

afterEach(() => vi.unstubAllEnvs())

// The comma depends on the ICU version.
it('writes a day the way people read it, and leaves anything else alone', () => {
  expect(fmtDay('2026-12-28')).toMatch(/^Mon,? 28 Dec$/)
  expect(fmtDay('soon')).toBe('soon')
})

it('gives the slot on the visitor clock, and nothing when that clock is IST', () => {
  vi.stubEnv('TZ', 'America/New_York')
  expect(visitorTime('2026-12-28', '10:00')).toMatch(/^Sun,? 23:30$/)
  vi.stubEnv('TZ', 'Asia/Kolkata')
  expect(visitorTime('2026-12-28', '10:00')).toBeNull()
})
