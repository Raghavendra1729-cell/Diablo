import { parseMatchResult, type MatchResult } from '@/lib/jobMatch'
import { readTab, writeTab } from '@/lib/tabStorage'

const KEY = 'diablo.match'

export interface SavedMatch {
  text: string
  result: MatchResult | null
}

export function loadMatch(): SavedMatch {
  const { text, result } = (readTab(KEY) ?? {}) as Record<string, unknown>
  const saved = typeof text === 'string' ? text : ''
  try {
    return { text: saved, result: result ? parseMatchResult(result) : null }
  } catch {
    return { text: saved, result: null }
  }
}

export function saveMatch(match: SavedMatch): void {
  writeTab(KEY, match.text || match.result ? match : null)
}
