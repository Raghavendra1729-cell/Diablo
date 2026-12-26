import { useId, useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'
import { useCalendar } from '@/hooks/useCalendar'
import { fmtDay, visitorTime } from '@/lib/dates'
import { ContactFields } from './ContactFields'
import { SlotPicker } from './SlotPicker'
import { inputClass } from './inputStyle'

interface Props {
  date?: string
  slots?: string[]
  onConfirm: (text: string) => void
  disabled: boolean
}

export const confirmationText = (date: string, slot: string, name: string, email: string) =>
  `Let's do ${date} at ${slot}. My name is ${name} and my email is ${email}.`

function todayInIndia(): string {
  return new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })
}

// Opens on the day the server found, if it found one; the visitor can always pick another.
export function BookingForm({ date: givenDate = '', slots: givenSlots, onConfirm, disabled }: Props) {
  const [date, setDate] = useState(givenDate)
  const [slot, setSlot] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const dateId = useId()
  const { slots, loading, error, fetchSlots } = useCalendar(givenSlots)
  const ownTime = slot ? visitorTime(date, slot) : null

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (date && slot && name && email && !disabled) {
      onConfirm(confirmationText(date, slot, name, email))
    }
  }

  return (
    <div className="p-4 bg-surface border border-line rounded-box">
      <h2 className="text-sm font-semibold">{date ? `Pick a time on ${fmtDay(date)}` : 'Book a call'}</h2>
      <p className="text-xs text-muted">Times are in IST (India).</p>
      <form onSubmit={submit} className="mt-3 space-y-4">
        <div>
          <label htmlFor={dateId} className="block text-sm font-semibold mb-1">
            Date
          </label>
          <input
            id={dateId}
            type="date"
            required
            min={todayInIndia()}
            disabled={disabled}
            value={date}
            onChange={(e) => {
              setDate(e.target.value)
              setSlot('')
              void fetchSlots(e.target.value)
            }}
            className={inputClass}
          />
        </div>

        {loading && (
          <div className="flex items-center gap-2 text-sm text-muted" role="status">
            <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
            Checking open times
          </div>
        )}

        {error && (
          <div className="text-sm bg-danger-bg text-danger rounded-control px-3 py-2" role="alert">
            {error}
          </div>
        )}

        {date && !loading && !error && slots.length === 0 && (
          <p className="text-sm text-muted">No open times on this date. Try another day.</p>
        )}

        {date && slots.length > 0 && (
          <SlotPicker slots={slots} selected={slot} disabled={disabled} onSelect={setSlot} />
        )}

        {slot && (
          <div className="space-y-3">
            {ownTime && <p className="text-sm text-muted">That is {ownTime} where you are.</p>}
            <ContactFields name={name} email={email} disabled={disabled} onName={setName} onEmail={setEmail} />
            <button
              type="submit"
              disabled={disabled}
              className="h-10 w-full cursor-pointer rounded-control bg-accent text-accent-ink text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-40"
            >
              Review booking
            </button>
          </div>
        )}
      </form>
    </div>
  )
}
