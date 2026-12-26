import { useSecondsLeft } from '@/hooks/useSecondsLeft'
import { fmtClock } from '@/lib/format'
import { fmtWait, LIMIT_TEXT, type Limit } from '@/lib/limits'
import { DirectLinks } from './DirectLinks'
import { RetryButton } from './RetryButton'

interface Props {
  limit: Limit
  // Only the latest question can be sent again.
  canRetry: boolean
  disabled: boolean
  onRetry: () => void
}

const ONE_HOUR_S = 3600

function Wait({ left, until }: { left: number; until: number | null }) {
  if (until === null) return <p>Wait a moment, then ask again.</p>
  if (left === 0) return <p>You can ask again now.</p>
  return (
    <p>
      Ask again in <span className="font-mono font-medium tabular-nums text-ink">{fmtWait(left)}</span>
      {left > ONE_HOUR_S && `, at ${fmtClock(new Date(until).toISOString())} your time`}
    </p>
  )
}

export function LimitNotice({ limit, canRetry, disabled, onRetry }: Props) {
  const left = useSecondsLeft(limit.until)
  const { title, detail } = LIMIT_TEXT[limit.reason]
  return (
    <div className="flex animate-receipt-in flex-col items-start gap-3 rounded-r-box border-l-[3px] border-warn bg-warn-bg px-4 py-3 text-sm text-muted">
      <div className="space-y-1">
        <p className="font-semibold text-warn">{title}</p>
        <p>
          {detail}
          {canRetry && ' Your question above is kept.'}
        </p>
      </div>
      {canRetry && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="text-warn">
            <RetryButton onRetry={onRetry} disabled={disabled || left > 0} label="Ask again" />
          </span>
          <Wait left={left} until={limit.until} />
        </div>
      )}
      <DirectLinks />
    </div>
  )
}
