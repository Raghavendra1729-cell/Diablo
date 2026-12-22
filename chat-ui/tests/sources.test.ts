import { describe, expect, it } from 'vitest'
import { repoName } from '@/lib/sources'

describe('sources', () => {
  it('takes the last part of a full repo name', () => {
    expect(repoName('owner/repo')).toBe('repo')
    expect(repoName('repo')).toBe('repo')
  })
})
