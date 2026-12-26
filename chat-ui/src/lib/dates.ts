// Booking dates and times are IST, whatever the visitor's own time zone is.
const IST_OFFSET_MINUTES = -330

// "2026-12-28" as "Mon, 28 Dec".
export function fmtDay(isoDay: string): string {
  const d = new Date(`${isoDay}T00:00:00Z`)
  if (Number.isNaN(d.getTime())) return isoDay
  return d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
}

// The slot on the visitor's own clock, or null when that clock already shows IST.
export function visitorTime(isoDay: string, slot: string): string | null {
  const d = new Date(`${isoDay}T${slot}:00+05:30`)
  if (Number.isNaN(d.getTime()) || d.getTimezoneOffset() === IST_OFFSET_MINUTES) return null
  return d.toLocaleString('en-GB', { weekday: 'short', hour: '2-digit', minute: '2-digit' })
}
