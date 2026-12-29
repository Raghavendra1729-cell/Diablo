import type { Source } from '@/api/types'
import { parseSources } from '@/lib/chatResponse'
import { plural } from '@/lib/format'

export type Verdict = 'backed' | 'partly' | 'none'

export interface MatchPoint {
  point: string
  verdict: Verdict
  reason: string
  sources: Source[]
}

// The done event of a job match, as docs/API.md describes it.
export interface MatchResult {
  // Set when the text had nothing to check; then there are no points.
  message: string | null
  points: MatchPoint[]
  not_checked: string[]
  ask: string[]
  searched_repos: number | null
}

export const VERDICT_TEXT: Record<Verdict, string> = {
  backed: 'Backed by his work',
  partly: 'Partly',
  none: 'No proof found',
}

const isVerdict = (value: unknown): value is Verdict => typeof value === 'string' && Object.hasOwn(VERDICT_TEXT, value)

function parsePoint(data: unknown): MatchPoint {
  const { point, verdict, reason, sources } = (data ?? {}) as Record<string, unknown>
  if (typeof point !== 'string' || !isVerdict(verdict)) throw new Error('The server returned an invalid point.')
  return { point, verdict, reason: typeof reason === 'string' ? reason : '', sources: parseSources(sources) }
}

export function parseMatchResult(data: unknown): MatchResult {
  const { message, points, not_checked, ask, searched_repos } = (data ?? {}) as Record<string, unknown>
  if (!Array.isArray(points) || !Array.isArray(not_checked) || !Array.isArray(ask)) throw new Error('The server returned an invalid job match.')
  return {
    message: typeof message === 'string' ? message : null,
    points: points.map(parsePoint),
    not_checked: not_checked.filter((item) => typeof item === 'string'),
    ask: ask.filter((item) => typeof item === 'string'),
    searched_repos: typeof searched_repos === 'number' ? searched_repos : null,
  }
}

const withVerdict = (points: MatchPoint[], verdict: Verdict) => points.filter((p) => p.verdict === verdict).length

export function headline(points: MatchPoint[]): string {
  const backed = withVerdict(points, 'backed')
  const one = backed === 1 || points.length === 1
  return `${backed} of ${plural(points.length, 'point')} ${one ? 'is' : 'are'} backed by his work`
}

// "2 partly, 1 without proof", or nothing when all points are backed.
export function theRest(points: MatchPoint[]): string {
  const partly = withVerdict(points, 'partly')
  const none = withVerdict(points, 'none')
  return [partly && `${partly} partly`, none && `${none} without proof`].filter(Boolean).join(', ')
}

// "8 of 8 points" would be too much praise when the text has more of them.
export const notChecked = (names: string[]) => `Not checked, because one check takes up to 8 points: ${names.join('; ')}.`

export const WRITTEN_BY_A_MODEL = 'A model wrote this from the files it found and can be wrong. Open the links to check it.'

// Always shown, because the model often leaves these points out of its list.
export const ONLY_HE_KNOWS = 'Years of experience, place of work, start date and salary are questions for him, not for his files.'

// For a mail or a hiring tool: plain text with the links written out.
export function matchAsText({ points, not_checked, ask }: MatchResult, page: string): string {
  const parts = points.map((p) =>
    [`${VERDICT_TEXT[p.verdict]}: ${p.point}`, p.reason, ...p.sources.map((s) => s.url)].filter(Boolean).join('\n'),
  )
  if (not_checked.length > 0) parts.push(notChecked(not_checked))
  parts.push(['Ask him', ONLY_HE_KNOWS, ...ask.map((item) => `- ${item}`)].join('\n'))
  return [`Job match for Linga Raghavendra\n${headline(points)}.`, ...parts, `${WRITTEN_BY_A_MODEL}\n${page}`].join('\n\n')
}
