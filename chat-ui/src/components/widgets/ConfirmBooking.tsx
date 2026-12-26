interface Props {
  onConfirm: (text: string) => void
  disabled: boolean
}

// The server books only after a plain yes to the details it has just repeated.
export const CONFIRM_TEXT = 'Yes, book it'

export function ConfirmBooking({ onConfirm, disabled }: Props) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <button
        type="button"
        disabled={disabled}
        onClick={() => onConfirm(CONFIRM_TEXT)}
        className="min-h-10 cursor-pointer rounded-control bg-accent px-4 text-sm font-semibold text-accent-ink disabled:cursor-not-allowed disabled:opacity-40"
      >
        {CONFIRM_TEXT}
      </button>
      <p className="text-sm text-muted">Or type what to change. Nothing is booked yet.</p>
    </div>
  )
}
