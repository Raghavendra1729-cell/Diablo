import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { ArrowUpRight } from 'lucide-react'
import { useCopy } from '@/hooks/useCopy'
import { safeUrl } from '@/lib/urls'

function CodeBlock({ children, className }: { children: React.ReactNode; className?: string }) {
  const { copied, copy } = useCopy()
  const language = className?.replace('language-', '') || 'code'

  return (
    <div className="overflow-hidden rounded-box border border-line bg-sunken">
      <div className="flex items-center justify-between border-b border-line px-3 py-1 font-sans text-xs text-muted">
        <span>{language}</span>
        <button type="button" aria-label={copied ? 'Copied' : 'Copy code'} onClick={() => copy(String(children))} className="cursor-pointer rounded-control hover:text-ink">
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="m-0 overflow-x-auto p-3 font-mono text-sm text-ink">
        <code className={className}>{children}</code>
      </pre>
    </div>
  )
}

const components: Components = {
  pre: ({ children }) => <>{children}</>,
  code: ({ children, className }) => {
    const isBlock = /language-/.test(className ?? '') || String(children).includes('\n')
    return isBlock ? <CodeBlock className={className}>{children}</CodeBlock> : <code>{children}</code>
  },
  a: ({ href, children }) => {
    const safe = href ? safeUrl(href, { allowMailto: true }) : null
    return safe ? (
      <a href={safe} target="_blank" rel="noopener noreferrer">
        {children}
        <ArrowUpRight className="inline size-3.5 align-baseline" aria-hidden="true" />
      </a>
    ) : (
      <span>{children}</span>
    )
  },
  // Headings inside an answer sit below the page's own headings.
  h1: ({ children }) => <h3>{children}</h3>,
  h2: ({ children }) => <h3>{children}</h3>,
  // Answers are built from indexed repo text, so an image URL could be steered to leak the chat.
  img: ({ alt }) => <span>{alt}</span>,
}

export function Markdown({ text }: { text: string }) {
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
      {text}
    </ReactMarkdown>
  )
}
