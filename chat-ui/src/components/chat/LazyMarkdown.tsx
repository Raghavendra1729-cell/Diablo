import { lazy, Suspense } from 'react'

const PlainText = ({ text }: { text: string }) => <p className="whitespace-pre-wrap">{text}</p>

// The markdown parser is about a third of the app and the first screen does not need it.
// If its file cannot be fetched, the answer is still readable as plain text.
const loadMarkdown = () =>
  import('./Markdown').then(
    (m) => ({ default: m.Markdown }),
    () => ({ default: PlainText }),
  )

const Parsed = lazy(loadMarkdown)

export const preloadMarkdown = () => void loadMarkdown()

export function LazyMarkdown({ text }: { text: string }) {
  return (
    <Suspense fallback={<PlainText text={text} />}>
      <Parsed text={text} />
    </Suspense>
  )
}
