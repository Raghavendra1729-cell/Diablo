import { describe, expect, it } from 'vitest'
import { headline, matchAsText, parseMatchResult, theRest, type MatchPoint, type Verdict } from '@/lib/jobMatch'

const FILE = 'https://github.com/o/Diablo/blob/a1b2c3d/backend/main.py#L1-L9'
const source = { kind: 'code' as const, repo: 'o/Diablo', path: 'backend/main.py', sha: 'a1b2c3d', start_line: 1, end_line: 9, url: FILE, score: 1 }
const verdicts = (...all: Verdict[]): MatchPoint[] => all.map((verdict) => ({ point: 'Python', verdict, reason: 'A reason.', sources: [] }))

describe('the first line of a job match', () => {
  it('counts the backed points', () => {
    expect(headline(verdicts('backed', 'backed', 'partly', 'none'))).toBe('2 of 4 points are backed by his work')
    expect(headline(verdicts('backed', 'none'))).toBe('1 of 2 points is backed by his work')
    expect(headline(verdicts('none', 'none'))).toBe('0 of 2 points are backed by his work')
    expect(headline(verdicts('none'))).toBe('0 of 1 point is backed by his work')
  })

  it('says what the other points are', () => {
    expect(theRest(verdicts('backed', 'partly', 'none', 'none'))).toBe('1 partly, 2 without proof')
    expect(theRest(verdicts('backed', 'none'))).toBe('1 without proof')
    expect(theRest(verdicts('backed'))).toBe('')
  })
})

describe('parseMatchResult', () => {
  const point = { point: 'Python', verdict: 'backed', reason: 'Diablo is written in it.', sources: [source] }
  const reply = { message: null, points: [point], not_checked: ['Kafka'], ask: ['Notice period'], searched_repos: 30, latency_ms: { total: 9000 } }

  it('reads a done event', () => {
    expect(parseMatchResult(reply)).toEqual({ message: null, points: [point], not_checked: ['Kafka'], ask: ['Notice period'], searched_repos: 30 })
  })

  it('refuses a reply without points or with an unknown verdict', () => {
    for (const bad of [null, {}, { ...reply, points: null }, { ...reply, not_checked: null }, { ...reply, points: [{ ...point, verdict: 'toString' }] }, { ...reply, points: [null] }]) {
      expect(() => parseMatchResult(bad)).toThrow(/invalid/)
    }
  })

  it('drops what is not text and a source without an address', () => {
    const odd = { ...reply, ask: [1, 'Visa'], searched_repos: null, points: [{ ...point, sources: [{ ...source, url: 5 }, source] }] }
    const { ask, searched_repos, points } = parseMatchResult(odd)
    expect(ask).toEqual(['Visa'])
    expect(searched_repos).toBeNull()
    expect(points[0]!.sources).toHaveLength(1)
  })
})

describe('matchAsText', () => {
  it('writes the verdicts, the reasons and the links as plain text', () => {
    const points: MatchPoint[] = [
      { point: 'APIs in Python', verdict: 'backed', reason: 'Diablo is a FastAPI service.', sources: [source] },
      { point: 'Kafka', verdict: 'none', reason: 'Nothing in the files that were found shows this.', sources: [] },
    ]
    const result = { message: null, points, not_checked: ['Go', 'Kubernetes'], ask: ['Notice period', 'Office in Bengaluru'], searched_repos: 30 }
    expect(matchAsText(result, 'https://diablo.example/match')).toBe(
      `Job match for Linga Raghavendra
1 of 2 points is backed by his work.

Backed by his work: APIs in Python
Diablo is a FastAPI service.
${FILE}

No proof found: Kafka
Nothing in the files that were found shows this.

Not checked, because one check takes up to 8 points: Go; Kubernetes.

Ask him
Years of experience, place of work, start date and salary are questions for him, not for his files.
- Notice period
- Office in Bengaluru

A model wrote this from the files it found and can be wrong. Open the links to check it.
https://diablo.example/match`,
    )
  })

  it('has no empty list when the model lists nothing to ask and everything was checked', () => {
    const text = matchAsText({ message: null, points: verdicts('backed'), not_checked: [], ask: [], searched_repos: 30 }, 'x')
    expect(text).toContain('not for his files.\n\nA model wrote this')
    expect(text).not.toContain('Not checked')
  })
})
