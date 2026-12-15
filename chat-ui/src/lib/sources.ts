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
