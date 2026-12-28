import type { ReactNode } from 'react'
import type { AnswerTiming } from '@/api/types'
import { fmtDuration, plural } from '@/lib/format'
import { toolLabel } from '@/lib/tools'

interface Props {
  timing: AnswerTiming
  searchedRepos: number | null
  sources: number
  tools?: string[]
}

const Num = ({ children }: { children: ReactNode }) => <span className="font-mono text-ink [word-spacing:-0.3em]">{children}</span>

function searchFact(repos: number | null, sources: number): string | null {
  const listed = sources > 0 ? `listed ${plural(sources, 'source')}` : null
  if (repos === null) return listed
  return [`searched ${plural(repos, 'repo')}`, listed].filter(Boolean).join(', ')
}

// One quiet line under an answer: what was searched and how long it took. Every part comes from the done event of
// this answer, and a part that did not happen is left out. A reply the server gave alone says so.
export function AnswerFacts({ timing, searchedRepos, sources, tools = [] }: Props) {
  const { search, firstToken, total } = timing
  const names = [...new Set(tools)].map(toolLabel)
  const searched = searchFact(searchedRepos, sources)
  const facts: { key: string; text: ReactNode }[] = []
  if (searched) facts.push({ key: 'searched', text: searched })
  if (names.length > 0) facts.push({ key: 'tools', text: `looked up: ${names.join(', ')}` })
  if (search > 0) facts.push({ key: 'search', text: <>search <Num>{fmtDuration(search)}</Num></> })
  if (firstToken !== null) facts.push({ key: 'first', text: <>first word <Num>{fmtDuration(firstToken)}</Num></> })
  else facts.push({ key: 'server', text: 'answered by the server, no model needed' })
  facts.push({ key: 'total', text: <>total <Num>{fmtDuration(total)}</Num></> })
  return (
    <ul aria-label="What this answer took" className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs leading-5 text-muted">
      {facts.map(({ key, text }) => (
        <li key={key} className="first-letter:uppercase">
          {text}
        </li>
      ))}
    </ul>
  )
}
