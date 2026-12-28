const APP = 'Diablo'

export const STATUS_TITLE = `Metrics – ${APP}`
export const MATCH_TITLE = `Check a job description – ${APP}`
export const CHAT_TITLE = `Ask about Linga's work – ${APP}`

export function chatTitle(firstQuestion?: string): string {
  const q = firstQuestion?.replace(/\s+/g, ' ').trim()
  if (!q) return CHAT_TITLE
  return `${q.length > 48 ? `${q.slice(0, 47).trimEnd()}…` : q} – ${APP}`
}
