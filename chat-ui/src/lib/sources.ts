import type { Source, TraceChunk } from '@/api/types'

type Located = Pick<TraceChunk, 'repo' | 'path' | 'sha' | 'start_line' | 'end_line'>

export const repoName = (fullName: string) => fullName.split('/').pop() ?? fullName

export function sourceLabel(s: Located): string {
  return `${repoName(s.repo)} / ${s.path} : lines ${s.start_line}-${s.end_line}`
}

export function sortSources(sources: Source[]): Source[] {
  return [...sources].sort(
    (a, b) =>
      repoName(a.repo).localeCompare(repoName(b.repo)) || a.path.localeCompare(b.path) || a.start_line - b.start_line,
  )
}

export type SourceGroup = 'notes' | 'repo' | 'file' | 'code'

export function sourceGroup(s: Pick<Source, 'kind'>): SourceGroup {
  switch (s.kind) {
    case 'profile':
      return 'notes'
    case 'repo_card':
      return 'repo'
    case 'code':
      return 'code'
    default:
      return 'file'
  }
}

export const GROUP_LABEL: Record<SourceGroup, string> = {
  notes: 'His notes',
  repo: 'Repository',
  file: 'Repo file',
  code: 'Code',
}

// Splits "a/b/c/file.py" into the folder part and the file name, so a long path
// can lose its middle and keep the name readable.
export function splitPath(path: string): { dir: string; name: string } {
  const cut = path.lastIndexOf('/')
  return cut < 0 ? { dir: '', name: path } : { dir: path.slice(0, cut + 1), name: path.slice(cut + 1) }
}

// My notes are read from the checkout and carry "HEAD", which says nothing to a visitor.
export const commitLabel = (sha: string) => (/^[0-9a-f]{7,40}$/i.test(sha) ? sha.slice(0, 7) : null)
