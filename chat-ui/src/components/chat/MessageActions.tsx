import { useCopy } from '@/hooks/useCopy'

interface Props {
  content: string
  requestId?: string
  onTrace: (requestId: string) => void
}

export function MessageActions({ content, requestId, onTrace }: Props) {
  const { copied, copy } = useCopy()
  return (
    <div className="flex items-center gap-4 text-sm">
      {requestId && (
        <button type="button" onClick={() => onTrace(requestId)} className="cursor-pointer rounded-control text-accent hover:underline">
          How this was answered
        </button>
      )}
      <button type="button" aria-label={copied ? 'Copied' : 'Copy answer'} onClick={() => copy(content)} className="cursor-pointer rounded-control text-muted hover:text-ink">
        {copied ? 'Copied' : 'Copy'}
      </button>
    </div>
  )
}
