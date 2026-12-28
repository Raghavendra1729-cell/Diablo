export function relativeTime(iso: string | number, now: number = Date.now()): string {
  const seconds = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 1000))
  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return `${Math.floor(hours / 24)} d ago`
}

export const NOT_MEASURED = 'not measured yet'

// A number and its unit stay on one line.
export const NBSP = '\u00a0'

export const fmtSeconds = (v: number | null) => (v === null ? NOT_MEASURED : `${v.toFixed(1)}${NBSP}s`)
export const count = (v: number | null | undefined) => v ?? NOT_MEASURED
export const fmtCount = (n: number) => n.toLocaleString('en-US')
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

// "26 Dec 2026". Days are UTC, like the backend counts them.
export const fmtDay = (iso: string) =>
  new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

export function secondsAgo(since: number, now: number = Date.now()): string {
  const s = Math.max(0, Math.floor((now - since) / 1000))
  if (s < 2) return 'just now'
  return `${s} seconds ago`
}

export const fmtDuration = (ms: number) => (ms < 1 ? `<1${NBSP}ms` : ms < 1000 ? `${Math.round(ms)}${NBSP}ms` : `${(ms / 1000).toFixed(1)}${NBSP}s`)

export const DASH = '—'

export const fmtPercent = (v: number | null | undefined) =>
  v === null || v === undefined ? NOT_MEASURED : `${Math.round(v * 100)}%`

// "09:05" in the visitor's time zone, or "not measured yet" when the time is missing or not a date.
export function fmtClock(iso: string | null | undefined): string {
  const d = iso ? new Date(iso) : null
  if (!d || Number.isNaN(d.getTime())) return NOT_MEASURED
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
}
