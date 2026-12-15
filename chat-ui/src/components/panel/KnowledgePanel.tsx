import { Loader2 } from 'lucide-react'
import type { IndexRepo, IndexStatus } from '@/api/types'
import { relativeTime } from '@/lib/format'
import { repoName } from '@/lib/sources'
import { VoiceLine } from '@/components/VoiceLine'

export function sortNewestFirst(repos: IndexRepo[]): IndexRepo[] {
  const time = (r: IndexRepo) => (r.indexed_at ? new Date(r.indexed_at).getTime() : -Infinity)
  return [...repos].sort((a, b) => time(b) - time(a))
}

function RepoState({ repo }: { repo: IndexRepo }) {
  if (repo.status === 'indexing') {
    return (
      <p className="flex items-center gap-1 text-xs text-muted" role="status">
        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
        indexing
      </p>
    )
  }
  if (repo.status === 'failed') {
    return (
      <>
        <p className="text-xs text-danger">failed</p>
        {repo.last_error && <p className="break-words text-xs text-muted">{repo.last_error}</p>}
      </>
    )
  }
  if (!repo.indexed_at) return <p className="text-xs text-muted">waiting to be indexed</p>
  const sha = repo.indexed_sha ? `, ${repo.indexed_sha.slice(0, 7)}` : ''
  return <p className="text-xs text-muted">indexed {relativeTime(repo.indexed_at)}{sha}</p>
}

interface Props {
  data: IndexStatus | null
  unavailable: boolean
  voiceNumber?: string | null
  showHeading?: boolean
}

export function KnowledgePanel({ data, unavailable, voiceNumber, showHeading = true }: Props) {
  const repos = data ? sortNewestFirst(data.repos) : []
  const latest = repos.find((r) => r.indexed_at)

  return (
    <section className="space-y-3">
      {showHeading && <h2 className="text-sm font-semibold text-ink">What Diablo knows</h2>}
      {!data ? (
        <p className="text-sm text-muted">{unavailable ? 'Not available right now.' : 'Loading'}</p>
      ) : (
        <>
          <p className="text-sm text-muted">
            {latest?.indexed_at
              ? `${repos.length} repositories and the resume. Last update: ${repoName(latest.full_name)}, ${relativeTime(latest.indexed_at)}.`
              : data.chunks
                ? `${data.chunks} searchable passages from his resume and repositories.`
                : 'No repository has been indexed yet.'}
          </p>
          <ul>
            {repos.map((repo) => (
              <li key={repo.full_name} className="border-b border-line py-2 first:border-t">
                <p className="truncate text-sm font-semibold text-ink" title={repo.full_name}>
                  {repoName(repo.full_name)}
                </p>
                <RepoState repo={repo} />
              </li>
            ))}
          </ul>
        </>
      )}
      <VoiceLine number={voiceNumber} />
    </section>
  )
}
