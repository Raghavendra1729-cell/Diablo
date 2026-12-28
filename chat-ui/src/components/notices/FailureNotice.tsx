import type { Failure } from '@/lib/failures'
import { DirectLinks } from './DirectLinks'
import { LimitNotice } from './LimitNotice'
import { RetryButton } from './RetryButton'

interface Props {
  failure: Failure
  canRetry: boolean
  disabled?: boolean
  onRetry: () => void
}

// Why there is no result. A limit has a countdown; anything else can be tried again at once.
export function FailureNotice({ failure, canRetry, disabled = false, onRetry }: Props) {
  if (failure.limit) return <LimitNotice limit={failure.limit} canRetry={canRetry} disabled={disabled} onRetry={onRetry} />
  return (
    <div className="flex animate-receipt-in flex-col items-start gap-3 rounded-r-box border-l-[3px] border-danger bg-danger-bg px-4 py-3 text-sm text-danger">
      <p className="font-medium">{failure.text}</p>
      {canRetry && <RetryButton onRetry={onRetry} disabled={disabled} />}
      <DirectLinks />
    </div>
  )
}
