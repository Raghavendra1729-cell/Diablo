import { Suspense } from 'react'
import { lazyPart } from '@/lib/lazyPart'

const PlainText = ({ text }: { text: string }) => <p className="whitespace-pre-wrap">{text}</p>

// The markdown parser is about a third of the app and the first screen does not need it.
const loadMarkdown = () => import('./Markdown').then((m) => m.Markdown)

// Without the parser an answer is still readable as plain text.
const Parsed = lazyPart(loadMarkdown, PlainText)

// A failure is ignored here, because Parsed tries again and has its own way out.
export const preloadMarkdown = () => void loadMarkdown().catch(() => {})

export function LazyMarkdown({ text }: { text: string }) {
  return (
    <Suspense fallback={<PlainText text={text} />}>
      <Parsed text={text} />
    </Suspense>
  )
}
