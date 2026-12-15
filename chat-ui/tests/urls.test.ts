import { describe, expect, it } from 'vitest'
import { safeUrl } from '@/lib/urls'

describe('safeUrl', () => {
  it('allows http and https only by default', () => {
    expect(safeUrl('https://github.com/a/b/blob/abc/x.py#L1-L2')).toBe('https://github.com/a/b/blob/abc/x.py#L1-L2')
    expect(safeUrl('mailto:a@b.com')).toBeNull()
    expect(safeUrl('javascript:alert(1)')).toBeNull()
    expect(safeUrl('/v1/status')).toBeNull()
    expect(safeUrl('not a url')).toBeNull()
  })

  it('allows mailto when asked', () => {
    expect(safeUrl('mailto:a@b.com', { allowMailto: true })).toBe('mailto:a@b.com')
    expect(safeUrl('data:text/html,hi', { allowMailto: true })).toBeNull()
  })
})
