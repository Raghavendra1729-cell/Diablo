import { describe, expect, it } from 'vitest'
import { repoName, sourceLabel } from '@/lib/sources'

describe('sources', () => {
  it('builds the chip label with repo name, path and lines', () => {
    expect(
      sourceLabel({
        repo: 'Raghavendra1729-cell/Multithreaded-Http-Server',
        path: 'src/server.py',
        sha: '286ce6f1a2b3c4d5e6f7',
        start_line: 41,
        end_line: 78,
      }),
    ).toBe('Multithreaded-Http-Server / src/server.py : lines 41-78')
  })

  it('takes the last part of a full repo name', () => {
    expect(repoName('owner/repo')).toBe('repo')
    expect(repoName('repo')).toBe('repo')
  })
})
