import { RotateCcw } from 'lucide-react'

interface Props {
  onRetry: () => void
  disabled: boolean
  label?: string
}

export function RetryButton({ onRetry, disabled, label = 'Retry' }: Props) {
  return (
    <button
      type="button"
      onClick={onRetry}
      disabled={disabled}
      className="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-control border border-current px-3 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-40"
    >
      <RotateCcw className="size-3.5" aria-hidden="true" />
      {label}
    </button>
  )
}
