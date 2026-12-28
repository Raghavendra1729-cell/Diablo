import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { Suggestion } from '@/lib/suggestions'

interface Props {
  example: Suggestion
  onAsk: (text: string) => void
  disabled?: boolean
  className: string
  children: ReactNode
}

// An example question goes into the chat. An example with a page of its own is a link to it.
export function Example({ example, onAsk, disabled, className, children }: Props) {
  if (example.to) {
    return (
      <Link to={example.to} className={className}>
        {children}
      </Link>
    )
  }
  return (
    <button type="button" disabled={disabled} onClick={() => onAsk(example.text)} className={className}>
      {children}
    </button>
  )
}
