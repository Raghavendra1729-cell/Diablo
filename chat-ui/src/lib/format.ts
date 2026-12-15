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

export const fmtMs = (v: number | null) => (v === null ? NOT_MEASURED : `${Math.round(v)} ms`)
export const fmtSeconds = (v: number | null) => (v === null ? NOT_MEASURED : `${v.toFixed(1)} s`)
export const fmtScore = (v: number | null | undefined) =>
  v === null || v === undefined ? NOT_MEASURED : v.toFixed(2)

export function secondsAgo(since: number, now: number = Date.now()): string {
  const s = Math.max(0, Math.floor((now - since) / 1000))
  return `${s} ${s === 1 ? 'second' : 'seconds'} ago`
}

export const fmtDuration = (ms: number) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`)
