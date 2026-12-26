import type { BookingDetails } from '@/api/types'
import { fmtDay } from '@/lib/dates'
import { safeUrl } from '@/lib/urls'

interface Props {
  details: BookingDetails
}

export function BookingReceipt({ details }: Props) {
  const { date, time, email } = details
  const meetUrl = details.meet_url ? safeUrl(details.meet_url) : null
  return (
    <div className="pl-4 border-l-2 border-ok">
      <h2 className="text-sm font-semibold">Booked</h2>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        <dt className="text-muted">Date</dt>
        <dd>{fmtDay(date)}</dd>
        <dt className="text-muted">Time</dt>
        <dd>{time} IST</dd>
        <dt className="text-muted">Email</dt>
        <dd className="break-all">{email}</dd>
      </dl>
      {meetUrl && (
        <a href={meetUrl} target="_blank" rel="noopener noreferrer" className="inline-block mt-2 text-sm text-accent underline">
          Join the video call
        </a>
      )}
      <p className="mt-2 text-xs text-muted">To cancel or move it, use the links in the Cal.com confirmation email.</p>
    </div>
  )
}
