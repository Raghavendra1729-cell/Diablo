import { Check, Copy, Route } from 'lucide-react'
import { useCopy } from '@/hooks/useCopy'

interface Props {
  content: string
  requestId?: string
  onTrace: (requestId: string) => void
}

const action =
  'inline-flex min-h-8 cursor-pointer items-center gap-1.5 rounded-control border border-line px-2.5 text-[0.8125rem] font-medium transition-colors hover:border-edge'

export function MessageActions({ content, requestId, onTrace }: Props) {
  const { copied, copy } = useCopy()
  const CopyIcon = copied ? Check : Copy
  return (
    <div className="flex flex-wrap items-center gap-2">
      {requestId && (
        <button type="button" onClick={() => onTrace(requestId)} className={`${action} text-ink hover:border-accent hover:text-accent`}>
          <Route className="size-3.5" aria-hidden="true" />
          How this was answered
        </button>
      )}
      <button type="button" aria-label={copied ? 'Copied' : 'Copy answer'} onClick={() => copy(content)} className={`${action} ${copied ? 'text-ok' : 'text-muted hover:text-ink'}`}>
        <CopyIcon className="size-3.5" aria-hidden="true" />
        {copied ? 'Copied' : 'Copy'}
      </button>
    </div>
  )
}
