import { useId, useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'
import { useCalendar } from '@/hooks/useCalendar'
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

export function BookingForm({ date: givenDate, slots: givenSlots, onConfirm, disabled }: Props) {
  const [pickedDate, setPickedDate] = useState('')
  const [slot, setSlot] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const dateId = useId()
  const calendar = useCalendar()

  const fixed = givenDate !== undefined && givenSlots !== undefined
  const date = fixed ? givenDate : pickedDate
  const slots = fixed ? givenSlots : calendar.slots
  const loading = !fixed && calendar.loading
  const error = fixed ? '' : calendar.error

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (date && slot && name && email && !disabled) {
      onConfirm(confirmationText(date, slot, name, email))
    }
  }

  return (
    <div className="mt-3 p-4 bg-surface border border-line rounded-box">
      <h2 className="text-sm font-semibold">{givenDate ? `Pick a time on ${givenDate}` : 'Schedule an interview'}</h2>
      <p className="text-xs text-muted">Times are in IST.</p>
      <form onSubmit={submit} className="mt-3 space-y-4">
        {!fixed && (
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
              value={pickedDate}
              onChange={(e) => {
                setPickedDate(e.target.value)
                setSlot('')
                void calendar.fetchSlots(e.target.value)
              }}
              className={inputClass}
            />
          </div>
        )}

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
          <p className="text-sm text-muted">No open times on this date.</p>
        )}

        {date && slots.length > 0 && (
          <SlotPicker slots={slots} selected={slot} disabled={disabled} onSelect={setSlot} />
        )}

        {slot && (
          <div className="space-y-3">
            <ContactFields name={name} email={email} disabled={disabled} onName={setName} onEmail={setEmail} />
            <button
              type="submit"
              disabled={disabled}
              className="h-10 w-full rounded-control bg-accent text-accent-ink text-sm font-semibold disabled:opacity-40"
            >
              Book this time
            </button>
          </div>
        )}
      </form>
    </div>
  )
}
