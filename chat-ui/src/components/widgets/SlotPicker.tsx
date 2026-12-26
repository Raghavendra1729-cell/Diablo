interface Props {
  slots: string[]
  selected: string
  disabled?: boolean
  onSelect: (slot: string) => void
}

export function SlotPicker({ slots, selected, disabled, onSelect }: Props) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Open times">
      {slots.map((slot) => (
        <button
          key={slot}
          type="button"
          disabled={disabled}
          aria-pressed={selected === slot}
          onClick={() => onSelect(slot)}
          className={`cursor-pointer px-3 h-10 text-sm tabular-nums border rounded-control disabled:cursor-not-allowed disabled:opacity-40 ${
            selected === slot
              ? 'bg-accent text-accent-ink border-accent'
              : 'border-line hover:border-accent'
          }`}
        >
          {slot}
        </button>
      ))}
    </div>
  )
}
